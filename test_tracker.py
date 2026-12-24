"""Runs the tracker against throwaway repos: python3 test_tracker.py"""
import http.client
import json
import os
import subprocess
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

tmp = Path(tempfile.mkdtemp()).resolve()
os.environ.update(REPO_TRACKER_CONFIG=str(tmp / "cfg"), GIT_CONFIG_GLOBAL=str(tmp / "gitconfig"), GIT_CONFIG_NOSYSTEM="1")
import tracker as T  # noqa: E402  (needs the env above)

ROOT = tmp / "src"
ROOT.mkdir()
sh = lambda *a, cwd=None: subprocess.run(a, cwd=cwd, check=True, capture_output=True, text=True).stdout
# Send "github.com" pushes to local bare repos, so no test touches the network.
(tmp / "gitconfig").write_text(f'[url "{tmp}/hub/"]\n\tinsteadOf = git@github.com:\n')


def repo(name, owner="me"):
    r = ROOT / name
    sh("git", "init", "-q", "-b", "main", str(r))
    sh("git", "init", "-q", "--bare", f"{tmp}/hub/{owner}/{r.name}.git")
    sh("git", "remote", "add", "origin", f"git@github.com:{owner}/{r.name}.git", cwd=r)
    return r


def refused(fn, text):
    try:
        fn()
    except T.Refused as e:
        assert text in str(e), e
    else:
        raise AssertionError(f"should have been refused: {text}")


t = T.Tracker(ROOT, "me", "1", {"a": "private", "pub": "public"})
t.live_visibility = lambda name: "public" if name == "pub" else "private"
head = lambda name: sh("git", "--git-dir", f"{tmp}/hub/me/{name}.git", "rev-parse", "main").strip()

# commit only what was picked, keep other staged work, push it
a = repo("a")
(a / "x [1].txt").write_text("hi")
(a / "staged.txt").write_text("later")
sh("git", "add", "staged.txt", cwd=a)
t.commit("a", ["x [1].txt"], "Add x")
assert sh("git", "show", "--format=", "--name-only", "HEAD", cwd=a).strip() == "x [1].txt"
assert sh("git", "log", "-1", "--format=%ae", cwd=a).strip() == "1+me@users.noreply.github.com"
assert t.changes(a) == [{"status": "A", "path": "staged.txt"}]
t.push("a")
assert head("a") == sh("git", "rev-parse", "HEAD", cwd=a).strip()

# deletes work; secrets block commit, draft and push; accepting is per content
(a / "x [1].txt").unlink()
t.commit("a", ["x [1].txt"], "Remove x")
key = "AKIA" + "ABCDEFGHIJKLMNOP"
(a / "k.txt").write_text(key)
refused(lambda: t.commit("a", ["k.txt"], "m"), "AWS key")
refused(lambda: t.draft("a", ["k.txt"]), "flagged")
f = t.describe(a)["findings"][0]
assert key not in json.dumps(f)
t.accept("a", f["id"])
t.commit("a", ["k.txt"], "m")
(a / "k.txt").write_text("AKIA" + "Z" * 16)
assert t.describe(a)["findings"], "a new secret in an accepted file must be flagged"
sh("git", "-c", "user.name=x", "-c", "user.email=x@x", "commit", "-qam", "by hand", cwd=a)
(a / "k.txt").unlink()
sh("git", "-c", "user.name=x", "-c", "user.email=x@x", "commit", "-qam", "removed", cwd=a)
refused(lambda: t.push("a"), "AWS key")  # still in history

# file-name rules and local personal data
(tmp / "cfg/personal.txt").write_text("phone = 5550100999\n")
(a / "note.txt").write_text("call 5550100999")
(a / ".env").write_text("A=1")
assert {x["rule"] for x in t.describe(a)["findings"]} == {"personal: phone", "sensitive file name"}
t.ignore("a", ".env")
assert ".env" not in [c["path"] for c in t.changes(a)]

# public repos need confirmation; other people's repos are refused
p = repo("nest/deep/pub")
(p / "f").write_text("1")
t.commit("nest/deep/pub", ["f"], "m")
refused(lambda: t.push("nest/deep/pub"), "public")
t.push("nest/deep/pub", confirm_public=True)
o = repo("other", "someone")
(o / "f").write_text("1")
refused(lambda: t.commit("other", ["f"], "m"), "not your")
refused(lambda: t.push("other"), "not your")
sh("git", "config", "remote.origin.pushurl", "git@github.com:someone/a.git", cwd=a)
assert t.owner(a)[0] == "other"
sh("git", "config", "--unset", "remote.origin.pushurl", cwd=a)

# a failed commit leaves new files unstaged
hook = p / ".git/hooks/pre-commit"
hook.parent.mkdir(exist_ok=True)
hook.write_text("#!/bin/sh\nexit 1\n")
hook.chmod(0o755)
(p / "g").write_text("1")
refused(lambda: t.commit("nest/deep/pub", ["g"], "m"), "Commit failed")
assert t.changes(p) == [{"status": "??", "path": "g"}] and (p / "g").exists()

# drafting, with a stand-in claude command that echoes its input
stub = tmp / "bin/claude"
stub.parent.mkdir()
stub.write_text('#!/bin/sh\necho "$@"\ncat\n')
stub.chmod(0o755)
os.environ["PATH"] = f"{stub.parent}:{os.environ['PATH']}"
hook.unlink()
out = t.draft("nest/deep/pub", ["g"])
assert "--tools  --no" in out and "new file: g" in out
stub.write_text('#!/bin/sh\necho "Run claude auth login"\nexit 1\n')
refused(lambda: t.draft("nest/deep/pub", ["g"]), "signed out")

# folders without a repo, and path escapes
(ROOT / "plain/sub").mkdir(parents=True)
(ROOT / "plain/sub/n.md").write_text("n")
(ROOT / "empty").mkdir()
s = t.scan()
assert s["loose"] == ["plain"] and {r["id"] for r in s["repos"]} == {"a", "nest/deep/pub", "other"}
refused(lambda: t.describe(t.resolve("../..")), "Unknown")
t.init("plain")
assert t.describe(ROOT / "plain")["owner"] == "none"
refused(lambda: t.push("plain"), "Nothing is committed")
t.commit("plain", ["sub/n.md", ".gitignore"], "First")
refused(lambda: t.push("plain"), "No GitHub repo")

# the web server rejects a missing token or a foreign Host
srv = ThreadingHTTPServer(("127.0.0.1", 0), None)
port = srv.server_address[1]
srv.RequestHandlerClass = T.make_handler(t, "tok", port)
threading.Thread(target=srv.serve_forever, daemon=True).start()


def call(method, path, **h):
    c = http.client.HTTPConnection("127.0.0.1", port)
    c.request(method, path, "{}" if method == "POST" else None, h)
    return c.getresponse().status


assert call("GET", "/") == 200 and call("GET", "/", Host="evil.test") == 403
assert call("POST", "/api/scan") == 403 and call("POST", "/api/scan", **{"X-Token": "tok"}) == 200
print("all tracker checks passed")
