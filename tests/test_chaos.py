"""Chaos matrix on the real login path (the cli fixture fakes login; here it is the real one with cookies from a file):
session expired, source unreadable, cool-down on disk, drifted version file and a flow GET each end in the documented exit code, never ok.
Rows that live elsewhere: 401 and network down (test_read_contract::test_auth_and_network_next_step), 403/429/challenge stop
(test_cooldown_next_step_and_doctor), required drift (test_required_drift_through_the_cli), write answered 429/403 (test_tasks)."""
import base64
import json
import os
import signal
import time
import types

import pytest

from test_cli import Resp, cli, run  # noqa: F401  (cli is a fixture)


def cookie_file(cli, tmp_path, monkeypatch, *, expires=None, name=None):
    stamp = int(time.time()) + 3600 if expires is None else expires
    path = tmp_path / "cookies.txt"
    path.write_text("# Netscape HTTP Cookie File\n" + "\n".join(
        f".wallapop.com\tTRUE\t/\tTRUE\t{stamp}\t{cookie}\tfake-{cookie}" for cookie in [name or cli.SESSION_COOKIE, "device_id"]) + "\n")
    monkeypatch.setattr(cli, "COOKIE_FILE", str(path))
    cli.login = cli.real_login


def answer(federated, version=None):
    def reply(method, url):
        if "version.json" in url:
            return Resp(body={"version": "8.1.0", "appId": "web"} if version is None else version)
        return federated
    return reply


@pytest.mark.parametrize("federated", [Resp(401), Resp(200, {})], ids=["401", "no-token"])
def test_federated_session_refused_is_exit_3(cli, capsys, monkeypatch, tmp_path, federated):
    cookie_file(cli, tmp_path, monkeypatch)
    cli.reply = answer(federated)
    code, env = run(cli, capsys, monkeypatch, "--json", "me")
    assert (code, env["ok"], env["outcome"], env["error"]["write_happened"]) == (3, False, "auth", False), env
    assert "user's chrome" in env["error"]["next_step"].lower()


def test_federated_session_5xx_is_exit_4(cli, capsys, monkeypatch, tmp_path):
    cookie_file(cli, tmp_path, monkeypatch)
    cli.reply = answer(Resp(503))
    code, env = run(cli, capsys, monkeypatch, "--json", "me")
    assert (code, env["ok"], env["outcome"]) == (4, False, "upstream_error")


def test_expired_session_cookie_in_the_file_is_exit_3_before_any_request(cli, capsys, monkeypatch, tmp_path):
    cookie_file(cli, tmp_path, monkeypatch, expires=int(time.time()) - 60)
    code, env = run(cli, capsys, monkeypatch, "--json", "me")
    assert (code, env["outcome"], cli.calls) == (3, "auth", [])


def test_unreadable_cookie_file_is_exit_3_not_a_crash(cli, capsys, monkeypatch, tmp_path):
    (tmp_path / "cookies.txt").write_text("not a netscape file\n")
    monkeypatch.setattr(cli, "COOKIE_FILE", str(tmp_path / "cookies.txt"))
    cli.login = cli.real_login
    code, env = run(cli, capsys, monkeypatch, "--json", "me")
    assert (code, env["outcome"], cli.calls) == (3, "auth", [])


def test_cool_down_on_disk_stops_before_login(cli, capsys, monkeypatch, tmp_path):
    cookie_file(cli, tmp_path, monkeypatch)
    (tmp_path / "halt").write_text(str(time.time() + 600))
    code, env = run(cli, capsys, monkeypatch, "--json", "me")
    assert (code, env["outcome"], cli.calls) == (5, "halted", [])


@pytest.mark.parametrize("version", [{"appId": "web"}, "<html>maintenance</html>"], ids=["no-version", "html"])
def test_version_file_drift_is_exit_4(cli, capsys, monkeypatch, tmp_path, version):
    cookie_file(cli, tmp_path, monkeypatch)
    cli.reply = answer(Resp(200), version=version)
    code, env = run(cli, capsys, monkeypatch, "--json", "me")
    assert (code, env["ok"], env["outcome"]) == (4, False, "upstream_error")
    assert [url for _, url in cli.calls if "federated" in url] == []  # the login stopped at the version read


def test_support_chatbot_get_is_a_write_and_signout_stays_browser_only(cli, capsys, monkeypatch):
    # the GET answers 201 and opens a support conversation, so it previews unless --confirm
    code, env = run(cli, capsys, monkeypatch, "--json", "ai-pg-chatbot")
    assert (code, env["outcome"], cli.calls) == (0, "preview", [])
    code, env = run(cli, capsys, monkeypatch, "--json", "ai-pg-chatbot", "--confirm")
    assert code == 0 and [m for m, _ in cli.calls] == ["GET"] and env["data"] == {}
    cli.calls.clear()
    code, env = run(cli, capsys, monkeypatch, "--json", "auth-go-to-signout", "--confirm")
    assert cli.calls == [] and (code, env["outcome"]) == (2, "usage")


def test_login_keeps_the_renewed_session_cookie_in_the_file(cli, capsys, monkeypatch, tmp_path):
    """The session endpoint answers with a fresh session cookie; the next run must start from it, 0600, nothing else lost."""
    cookie_file(cli, tmp_path, monkeypatch)
    renewed = int(time.time()) + 30 * 86400

    def request(self, method, url, **kw):
        cli.calls.append((method.upper(), url))
        if "federated" in url:
            self.cookies.set("accessToken", "a.b.c", domain=".wallapop.com")
            self.cookies.set(cli.SESSION_COOKIE, "renewed", domain=".wallapop.com", path="/", expires=renewed)
        return Resp(200, {"version": "8.1.0", "appId": "web"} if "version.json" in url else {})
    monkeypatch.setattr(cli.requests.Session, "request", request)
    cli.real_login()
    text = (tmp_path / "cookies.txt").read_text()
    assert f"{renewed}\t{cli.SESSION_COOKIE}\trenewed" in text and "device_id\tfake-device_id" in text
    assert oct((tmp_path / "cookies.txt").stat().st_mode & 0o777) == "0o600"
    cli.real_login()  # unchanged value on the next call: no rewrite needed, nothing breaks
    assert (tmp_path / "cookies.txt").read_text() == text


def chrome_cookie(cli, value, expires=None):
    from http.cookiejar import Cookie
    stamp = int(time.time()) + 3600 if expires is None else expires
    return Cookie(0, cli.SESSION_COOKIE, value, None, False, ".wallapop.com", True, True, "/", True, True, stamp, False, None, None, {})


def accounts(cli, monkeypatch, **owners):
    """The site refuses every session but those of `owners` (session cookie -> account id), whose bearer names the account. Returns the exchanges seen."""
    import http.cookiejar
    seen = []

    def request(self, method, url, **kw):
        cli.calls.append((method.upper(), url))
        if "version.json" in url: return Resp(200, {"version": "8.1.0", "appId": "web"})
        if "federated" in url:
            seen.append(session := self.cookies.get(cli.SESSION_COOKIE))
            if session not in owners: return Resp(401)
            claims = base64.urlsafe_b64encode(json.dumps({"sub": owners[session], "exp": int(time.time()) + 600}).encode()).decode().rstrip("=")
            self.cookies.set("accessToken", f"header.{claims}.signature", domain=".wallapop.com")
        return Resp(200, {"id": "me"})
    monkeypatch.setattr(cli.requests.Session, "request", request)

    def chrome(value):
        jar = http.cookiejar.CookieJar(); jar.set_cookie(chrome_cookie(cli, value))
        monkeypatch.setattr(cli, "chrome_jar", lambda: jar)
    return seen, chrome


def test_a_refused_session_is_replaced_from_the_user_chrome_and_the_login_repeats_once(cli, capsys, monkeypatch, tmp_path):
    cookie_file(cli, tmp_path, monkeypatch)
    seen, chrome = accounts(cli, monkeypatch, newer="alice")
    chrome("newer")
    assert run(cli, capsys, monkeypatch, "--json", "me")[0] == 0 and len(seen) == 2  # no account on record: the first one is accepted
    assert "newer" in (tmp_path / "cookies.txt").read_text() and (tmp_path / "cookies.txt.account").read_text() == "alice"
    cookie_file(cli, tmp_path, monkeypatch)
    seen, chrome = accounts(cli, monkeypatch)
    chrome("refused-too")
    code, _ = run(cli, capsys, monkeypatch, "--json", "me")
    assert code == 3 and len(seen) == 2 and "refused-too" not in (tmp_path / "cookies.txt").read_text()  # one repeat, then the stop


def test_a_renewal_never_switches_accounts(cli, capsys, monkeypatch, tmp_path):
    cookie_file(cli, tmp_path, monkeypatch)
    mine = "fake-" + cli.SESSION_COOKIE
    accounts(cli, monkeypatch, **{mine: "alice"})
    assert run(cli, capsys, monkeypatch, "--json", "me")[0] == 0  # a normal login puts the account on record, without an extra request
    assert len(cli.calls) == 3
    _, chrome = accounts(cli, monkeypatch, other="bob", newer="alice")
    chrome("other")
    before = (tmp_path / "cookies.txt").read_text()
    code, env = run(cli, capsys, monkeypatch, "--json", "me")
    assert (code, env["outcome"]) == (3, "auth") and "same account" in env["error"]["message"] and "other" not in json.dumps(env["error"])
    assert (tmp_path / "cookies.txt").read_text() == before and not [u for _, u in cli.calls[3:] if "/users/me" in u]
    chrome("newer")
    assert run(cli, capsys, monkeypatch, "--json", "me")[0] == 0 and "newer" in (tmp_path / "cookies.txt").read_text()
    (tmp_path / "cookies.txt").unlink()  # the deliberate switch
    chrome("other")
    assert run(cli, capsys, monkeypatch, "--json", "me")[0] == 0 and (tmp_path / "cookies.txt.account").read_text() == "bob"


def test_the_same_chrome_session_cannot_help_so_it_stays_exit_3_after_one_request(cli, capsys, monkeypatch, tmp_path):
    cookie_file(cli, tmp_path, monkeypatch)
    import http.cookiejar
    same = http.cookiejar.CookieJar(); same.set_cookie(chrome_cookie(cli, "fake-" + cli.SESSION_COOKIE))
    monkeypatch.setattr(cli, "chrome_jar", lambda: same)
    cli.reply = answer(Resp(401))
    code, env = run(cli, capsys, monkeypatch, "--json", "me")
    assert (code, env["outcome"]) == (3, "auth") and len([c for c in cli.calls if "federated" in c[1]]) == 1
    assert "open es.wallapop.com once in the user's Chrome" in env["error"]["next_step"]


def test_no_cookie_file_and_a_chrome_session_logs_in_from_the_profile_files(cli, capsys, monkeypatch, tmp_path):
    import http.cookiejar
    fresh = http.cookiejar.CookieJar(); fresh.set_cookie(chrome_cookie(cli, "chrome-session"))
    monkeypatch.setattr(cli, "chrome_jar", lambda: fresh)
    monkeypatch.setattr(cli, "COOKIE_FILE", str(tmp_path / "none.txt"))
    cli.login = cli.real_login
    cli.reply = answer(Resp(401))
    run(cli, capsys, monkeypatch, "--json", "me")
    assert (tmp_path / "none.txt").exists() is False  # the profile cookie is the one in use: nothing newer to copy
    assert cli.calls and "federated" in cli.calls[-1][1]


@pytest.mark.parametrize("stop", ["bug", "interrupt", "sigterm"])
def test_whatever_stops_the_command_once_the_write_left_is_unconfirmed(cli, capsys, monkeypatch, stop):
    def reply(method, url):
        if stop == "sigterm": os.kill(os.getpid(), signal.SIGTERM)
        raise ZeroDivisionError if stop == "bug" else KeyboardInterrupt
    cli.reply = reply
    old = signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(RuntimeError("nobody turned SIGTERM into an envelope")))
    try:
        code, env = run(cli, capsys, monkeypatch, "--json", "listing", "sold", "it1", "--confirm")
        assert (code, env["outcome"], env["error"]["write_happened"], len(cli.calls)) == (6, "unconfirmed", "unknown", 1), env
        cli.STAGES.clear()  # a new process: the same stop in a read wrote nothing
        code, env = run(cli, capsys, monkeypatch, "--json", "me")
        assert (code, env["outcome"], env["error"]["write_happened"]) == (1, "local_error", False)
    finally:
        signal.signal(signal.SIGTERM, old)


def test_the_account_file_never_blocks_a_login_and_an_empty_one_accepts_nobody(cli, capsys, monkeypatch, tmp_path):
    cookie_file(cli, tmp_path, monkeypatch)
    accounts(cli, monkeypatch, **{"fake-" + cli.SESSION_COOKIE: "alice"})
    real = os.replace

    def read_only(src, dst):
        if str(dst).endswith(".account"): raise PermissionError(13, "Permission denied")
        real(src, dst)
    monkeypatch.setattr(cli.os, "replace", read_only)
    assert run(cli, capsys, monkeypatch, "--json", "me")[0] == 0 and not (tmp_path / "cookies.txt.account").exists()
    monkeypatch.setattr(cli.os, "replace", real)
    (tmp_path / "cookies.txt.account").write_text("")
    _, chrome = accounts(cli, monkeypatch, other="bob")
    chrome("other")
    assert run(cli, capsys, monkeypatch, "--json", "me")[0] == 3 and "other" not in (tmp_path / "cookies.txt").read_text()


def test_user_agent_is_the_user_chromes_own(cli, tmp_path, monkeypatch):
    (tmp_path / "chrome").mkdir(); (tmp_path / "chrome/Last Version").write_text("188.0.1.2")
    monkeypatch.setattr(cli, "PROFILE", str(tmp_path / "chrome"))
    assert cli.chrome_major(cli.PROFILE) == 188
    monkeypatch.setattr(cli, "PROFILE", str(tmp_path / "no-chrome"))
    assert cli.chrome_major(cli.PROFILE) > 0  # no Last Version: the library fallback, not Chrome/0.0.0.0


def test_writes_never_follow_redirects(cli, monkeypatch):
    seen = {}
    monkeypatch.setattr(cli, "CONFIRM", True)
    cli.call(types.SimpleNamespace(request=lambda method, url, **kw: seen.update(kw) or Resp()), "PUT", "/a")
    assert seen["allow_redirects"] is False


def test_renewal_keeps_other_cookies_of_the_file(cli, monkeypatch, tmp_path):
    cookie_file(cli, tmp_path, monkeypatch)
    path = tmp_path / "cookies.txt"
    path.write_text(path.read_text() + f".example.com\tTRUE\t/\tTRUE\t{int(time.time()) + 3600}\tkept\tyes\n")
    s = cli.requests.Session()
    s.cookies.set(cli.SESSION_COOKIE, "renewed", domain=".wallapop.com", path="/", expires=int(time.time()) + 7200)
    cli.save_session(s.cookies, {cli.SESSION_COOKIE: "old"})
    text = path.read_text()
    assert "renewed" in text and "kept" in text
