#!/usr/bin/env python3
"""Offline checks of halts, cool-down and write stages against a fake transport (no network, nothing sent).
usage: uv run --with requests --with yt-dlp python tools/test-transport.py"""
import os, runpy, tempfile, time
from pathlib import Path

os.environ["WALLAPOP_STATE_DIR"] = tempfile.mkdtemp()
env = runpy.run_path(str(Path(__file__).resolve().parents[1] / "wallapop"))["main"].__globals__
CliError, call, sent = env["CliError"], env["call"], []


class Resp:
    def __init__(self, status, headers=None): self.status_code, self.headers, self.text, self.content = status, headers or {}, "", b""
    def json(self): return {}


class Fake:
    def __init__(self, *answers): self.answers = list(answers)
    def request(self, method, url, **kw):
        assert kw["allow_redirects"] is False
        sent.append((method, url)); return self.answers.pop(0)


def code(fn):
    try: fn()
    except CliError as e: return e.code
    return 0


env["time"].sleep = lambda s: None
env["CONFIRM"] = True
# a 2xx write, then a 5xx write: exit 4 and write_happened stays True (the later failure never hides the landed write)
assert code(lambda: call(Fake(Resp(200)), "PUT", "/a")) == 0
assert code(lambda: call(Fake(Resp(503)), "PUT", "/b")) == 4 and env["write_happened"]() is True
env["STAGES"].clear()
assert code(lambda: call(Fake(Resp(502)), "DELETE", "/c")) == 4 and env["write_happened"]() is None
env["STAGES"].clear()
assert code(lambda: call(Fake(Resp(409)), "DELETE", "/c")) == 4 and env["write_happened"]() is False
# a challenge on a 200 halts with exit 5 and stores the full Retry-After (no 1 h cap)
assert code(lambda: call(Fake(Resp(200, {"cf-mitigated": "challenge", "Retry-After": "7200"})), "GET", "/d")) == 5
assert env["halt_until"]() - time.time() > 7000
n = len(sent)
assert code(lambda: call(Fake(Resp(200)), "GET", "/e")) == 5 and len(sent) == n  # refused under the lock, nothing sent
print("PASS: write stages, 5xx write_unverified, challenge halt, uncapped Retry-After, halt checked before sending")
