"""Chaos matrix on the real login path (the cli fixture fakes login; here it is the real one with cookies from a file):
session expired, source unreadable, cool-down on disk, drifted version file and a flow GET each end in the documented exit code, never ok.
Rows that live elsewhere: 401 and network down (test_read_contract::test_auth_and_network_next_step), 403/429/challenge stop
(test_cooldown_next_step_and_doctor), required drift (test_required_drift_through_the_cli), write answered 429/403 (test_tasks)."""
import json
import time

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
    assert "log in" in env["error"]["next_step"].lower()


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


def test_support_chatbot_history_is_a_preview_never_a_request(cli, capsys, monkeypatch):
    # incident 24/11: the browser-navigation GET answered 201 and opened a support conversation on the real account
    code, env = run(cli, capsys, monkeypatch, "--json", "ai-pg-chatbot")
    assert (code, env["outcome"], cli.calls) == (0, "preview", [])
    code, env = run(cli, capsys, monkeypatch, "--json", "ai-pg-chatbot", "--confirm")
    assert cli.calls == [] and env["outcome"] in ("preview", "usage")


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
