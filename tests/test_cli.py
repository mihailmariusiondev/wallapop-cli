"""Offline suite: pytest-socket blocks the network (pyproject addopts), and the HTTP transport is replaced by a recorder."""
import argparse
import csv
import io
import json
import os
import re
import sys
import types
from pathlib import Path

import pytest
import requests

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "wallapop"
CODE = compile(CLI.read_text(encoding="utf-8"), str(CLI), "exec")  # once: compiling per command was a quarter of the suite
DOCS = ROOT / "docs"
SENT = "ZZID"


class Resp:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self.body = status, {} if body is None else body
        self.headers = {"content-type": "application/json", **(headers or {})}
        self.text = json.dumps(self.body); self.content = self.text.encode()

    def json(self):
        return self.body


@pytest.fixture
def cli(tmp_path, monkeypatch):
    """A fresh CLI module per test (its globals collect previews), state in tmp, a recording transport and a fake login."""
    monkeypatch.setenv("WALLAPOP_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))  # never the real user config
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))  # nor the real default cookie jar
    monkeypatch.setenv("WALLAPOP_CHROME_PROFILE", str(tmp_path / "no-chrome"))
    monkeypatch.delenv("WALLAPOP_COOKIE_FILE", raising=False)
    monkeypatch.setenv("WALLAPOP_PUBNUB_PUB", "pub"); monkeypatch.setenv("WALLAPOP_PUBNUB_SUB", "sub")
    m = types.ModuleType("wallapop_under_test"); m.__file__ = str(CLI)
    exec(CODE, m.__dict__)
    m.calls, m.reply = [], lambda method, url: Resp()

    def request(self, method, url, **kw):
        m.calls.append((method.upper(), url))
        return m.reply(method.upper(), url)
    monkeypatch.setattr(requests.Session, "request", request)
    m.real_login, m.login = m.login, lambda source=None: requests.Session()
    m.time = types.SimpleNamespace(sleep=lambda s: None, time=__import__("time").time)
    return m


def run(m, capsys, monkeypatch, *argv):
    monkeypatch.setattr(sys, "argv", ["wallapop", *argv])
    code = m.main()
    out = capsys.readouterr().out
    return code, json.loads(out)


def argv_for(m, name):
    """Placeholder arguments that satisfy one command's parser."""
    sub = next(a for a in m.p._actions if isinstance(a, argparse._SubParsersAction)).choices[name]
    out = [SENT] * m.ACTIONS[name][1].split("/").count("{}") if name in m.ACTIONS else []
    for a in sub._actions:
        if isinstance(a, argparse._HelpAction) or (name in m.ACTIONS and not a.option_strings):
            continue
        val = str(next(iter(a.choices))) if a.choices else "1" if a.type in (int, float) else str(CLI) if a.dest in ("file", "files", "photo") else SENT
        if a.option_strings:
            if a.dest == "data": out += ["--data", "{}"]
            elif a.required: out += [a.option_strings[0]] + ([] if a.nargs == 0 else [val])
        elif a.nargs == "+":
            out += [val] * 4  # reply's legacy form CHANNEL FROM_USER TO_USER TEXT, several ids elsewhere
        elif a.nargs != "?":
            out.append(val)
    return out


def preview_commands():
    with (DOCS / "inventory.tsv").open(encoding="utf-8") as f:
        return sorted({r["cli"] for r in csv.DictReader(f, delimiter="\t") if r["class"] == "site" and r["mode"] == "dry-run"})


def test_every_write_previews_without_sending(cli, capsys, monkeypatch):
    names = preview_commands()
    assert len(names) > 100
    monkeypatch.setattr(sys, "stdin", io.StringIO("old-example\nnew-example\n"))
    for name in names:
        if name == "review-create": continue  # resolves the sale with reads first (tests/test_tasks.py)
        fresh = types.ModuleType("w"); fresh.__file__ = str(CLI)
        exec(CODE, fresh.__dict__)
        fresh.login = cli.login
        code, env = run(fresh, capsys, monkeypatch, "--json", name, *argv_for(fresh, name))
        assert (code, env["outcome"]) == (0, "preview"), (name, env)
        assert env["data"]["requests"], name
    assert cli.calls == []


def test_no_command_writes_without_confirm(cli, capsys, monkeypatch):
    """Every command the parser knows, run without --confirm: only GET/HEAD reads or the inventory's read-POSTs may reach the transport."""
    sub = next(a for a in cli.p._actions if isinstance(a, argparse._SubParsersAction))
    read_posts = {n for n, (m, _, mode) in cli.ACTIONS.items() if mode == "live"}
    monkeypatch.setattr(sys, "stdin", io.StringIO("old-example\nnew-example\n"))
    for name in sorted(set(sub.choices) - {"drift"}):  # drift --live is not passed; offline drift is covered below
        fresh = types.ModuleType("w"); fresh.__file__ = str(CLI)
        exec(CODE, fresh.__dict__)
        fresh.login, fresh.web_session, fresh.time = cli.login, lambda source=None: (requests.Session(), {}), cli.time
        before = len(cli.calls)
        monkeypatch.setattr(sys, "argv", ["wallapop", "--json", name, *argv_for(fresh, name)])
        fresh.main(); capsys.readouterr()
        sent = [m for m, _ in cli.calls[before:] if m not in ("GET", "HEAD")]
        assert not sent or name in read_posts, (name, sent)


def test_password_change_reads_stdin_and_redacts(cli, capsys, monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO("old-example\nnew-example\n"))
    code, env = run(cli, capsys, monkeypatch, "--json", "password-change", "--password-stdin")
    assert (code, env["outcome"]) == (0, "preview") and "example" not in json.dumps(env) and cli.calls == []
    code, env = run(cli, capsys, monkeypatch, "--json", "password-change", "--old", "x")
    assert code == 2


def test_doctor_live_is_one_request(cli, capsys, monkeypatch):
    cli.web_session = lambda source=None: (requests.Session(), {})
    cli.reply = lambda method, url: Resp(200, {"user": {"name": "x"}, "expires": "2030-01-01T00:00:00Z"})
    code, env = run(cli, capsys, monkeypatch, "--json", "doctor", "--live")
    assert code == 0 and env["data"]["api"]["state"] == "accepted" and len(cli.calls) == 1
    cli.reply = lambda method, url: Resp(200, {})
    code, env = run(cli, capsys, monkeypatch, "--json", "doctor", "--live")
    assert code == 3 and env["outcome"] == "auth" and len(cli.calls) == 2


def test_success_envelope_from_offline_doctor(cli, capsys, monkeypatch):
    code, env = run(cli, capsys, monkeypatch, "doctor", "--json")
    assert code == 0 and env["ok"] and env["outcome"] == "ok" and env["schema_version"] == 2 and env["error"] is None
    assert set(env["data"]["exit_codes"]) == {"0", "1", "2", "3", "4", "5", "6"}
    assert cli.calls == []


def test_usage_error_envelope(cli, capsys, monkeypatch):
    code, env = run(cli, capsys, monkeypatch, "--json", "no-such-command")
    assert code == 2 and env["outcome"] == "usage"
    assert set(env["error"]) >= {"code", "message", "retryable", "write_happened", "next_step"}


@pytest.mark.parametrize("flag", ["--conf", "--con", "--dry"])
def test_abbreviated_flags_rejected(cli, capsys, monkeypatch, flag):
    code, env = run(cli, capsys, monkeypatch, "--json", "delete", SENT, flag)
    assert code == 2 and env["outcome"] == "usage"


def test_auth_error_without_session(cli, capsys, monkeypatch):
    cli.login, cli.cookie_source = cli.real_login, lambda: ("chrome-session", {})  # a Chrome profile without the session cookie
    code, env = run(cli, capsys, monkeypatch, "--json", "me")
    assert code == 3 and env["outcome"] == "auth" and cli.calls == []


def test_blocked_halts_and_stores_cooldown(cli, capsys, monkeypatch, tmp_path):
    cli.reply = lambda method, url: Resp(429, headers={"Retry-After": "120"})
    code, env = run(cli, capsys, monkeypatch, "--json", "me")
    assert code == 5 and env["outcome"] == "halted" and (tmp_path / "halt").exists()
    sent = len(cli.calls)
    code, env = run(cli, capsys, monkeypatch, "--json", "me")
    assert code == 5 and len(cli.calls) == sent  # the cool-down stops the next command before it sends


def test_a_block_that_says_retry_after_0_still_waits_a_minute(cli, capsys, monkeypatch):
    cli.reply = lambda method, url: Resp(429, headers={"Retry-After": "0"})
    assert run(cli, capsys, monkeypatch, "--json", "me")[0] == 5 and cli.halt_until() > cli.time.time() + 50


def test_upstream_error(cli, capsys, monkeypatch):
    cli.reply = lambda method, url: Resp(500, {"error": "boom"})
    code, env = run(cli, capsys, monkeypatch, "--json", "me")
    assert code == 4 and env["outcome"] == "upstream_error" and env["error"]["write_happened"] is False


def fixture_body(cli, name):
    example = json.loads((DOCS / "fixtures" / name).read_text(encoding="utf-8"))
    req = example["request"]
    schema = cli.response_schema(req["method"], req["path"].replace("{}", "example-id")) or {}
    return cli.restore_masked(example["body"], schema)


def test_chats_parser_on_fixture(cli, capsys, monkeypatch):
    cli.reply = lambda method, url: Resp(200, fixture_body(cli, "chats.json"))
    code, env = run(cli, capsys, monkeypatch, "--json", "chats")
    assert code == 0 and env["data"]
    assert set(env["data"][0]) == {"id", "with", "with_id", "item", "unread", "last_at", "last_from", "last_type", "last"}


def test_chat_parser_on_fixture(cli, capsys, monkeypatch):
    cli.reply = lambda method, url: Resp(200, fixture_body(cli, "chat.json"))
    code, env = run(cli, capsys, monkeypatch, "--json", "chat", SENT)
    assert code == 0 and env["data"]["messages"] and {"at", "from", "text"} <= set(env["data"]["messages"][0])


def test_me_returns_fixture_body(cli, capsys, monkeypatch):
    cli.reply = lambda method, url: Resp(200, fixture_body(cli, "me.json"))
    code, env = run(cli, capsys, monkeypatch, "--json", "me")
    assert code == 0 and env["ok"] and isinstance(env["data"], dict)


def test_config_example_uses_generic_defaults(cli, tmp_path, monkeypatch):
    settings = tmp_path / "config"
    settings.write_text((ROOT / "config.example").read_text())
    monkeypatch.setattr(cli, "CONFIG_FILE", str(settings))
    parsed = cli.read_config()
    assert parsed == {
        "WALLAPOP_CHROME_PROFILE": "~/.config/google-chrome",
        "WALLAPOP_STATE_DIR": "~/.local/state/wallapop-cli",
        "WALLAPOP_MIN_REQUEST_GAP": "1",
    }


@pytest.mark.filterwarnings("ignore::UserWarning")
def test_network_is_blocked():
    import socket
    with pytest.raises(Exception, match="(?i)socket"):
        socket.create_connection(("192.0.2.1", 443), timeout=1)


def test_every_command_has_help(cli):
    sub = next(a for a in cli.p._actions if isinstance(a, argparse._SubParsersAction))
    assert len(sub.choices) > 300
    assert [n for n, q in sub.choices.items() if not (q.description or "").strip()] == []


def test_drift_offline_checks_fixtures(cli, capsys, monkeypatch):
    code, env = run(cli, capsys, monkeypatch, "--json", "drift")
    assert code == 0 and env["data"]["live"] is False and env["data"]["fixtures"] > 300 and env["data"]["drift"] is False and cli.calls == []
    cli.LOCAL_COMMANDS = cli.LOCAL_COMMANDS - {"drift"}  # a command the inventory does not map is drift, not ok
    code, env = run(cli, capsys, monkeypatch, "--json", "drift")
    assert code == 0 and env["data"]["drift"] is True and env["data"]["commands_not_in_inventory"] == ["drift"]


def test_settings_env_then_config_file_then_default(tmp_path, monkeypatch):
    (tmp_path / "wallapop-cli").mkdir()
    (tmp_path / "wallapop-cli/config").write_text('# comment\nWALLAPOP_CHROME_PROFILE="/p/from-file"\nWALLAPOP_BROWSER_CMD=start-chrome\n')
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    for name in ("WALLAPOP_CHROME_PROFILE", "WALLAPOP_BROWSER_CMD", "WALLAPOP_STATE_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("WALLAPOP_BROWSER_CMD", "from-env")

    def load():
        m = types.ModuleType("wallapop_config_test"); m.__file__ = str(CLI)
        exec(CODE, m.__dict__)
        return m
    m = load()
    assert (m.PROFILE, m.BROWSER_CMD) == ("/p/from-file", "from-env")
    assert m.STATE.endswith("/.local/state/wallapop-cli")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "none"))
    assert load().PROFILE.endswith("/.config/google-chrome")


@pytest.mark.parametrize("argv", [
    ["add-payment-card", "--header", "Authorization=Bearer SYNTHETIC_CANARY"],
    ["api", "bff-sales-as-seller", "--header", "Authorization=Bearer SYNTHETIC_CANARY"],
    ["search", "--param", "token=SYNTHETIC_CANARY"],
    ["api", "search-my-catalogue", "--data", '{"filter": {"token": "SYNTHETIC_CANARY"}}'],
    ["add-payment-card", "--data", '{"token": "SYNTHETIC_CANARY"}'],
    ["add-payment-card", "--param", "access_token=SYNTHETIC_CANARY"],
    ["payout", "--data", '{"iban": "SYNTHETIC_CANARY"}'],
    ["edit", "x", "--data", '{"nested": {"cvv": "SYNTHETIC_CANARY"}}'],
    ["profile-set", "--field", "password=SYNTHETIC_CANARY"],
])
def test_secrets_on_argv_are_refused(cli, capsys, monkeypatch, argv):
    code, env = run(cli, capsys, monkeypatch, "--json", *argv)
    assert (code, env["outcome"]) == (2, "usage") and "stdin" in env["error"]["next_step"] and cli.calls == []
    assert "SYNTHETIC_CANARY" not in json.dumps(env)


def test_data_stdin_carries_secret_bodies(cli, capsys, monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"token": "SYNTHETIC_CANARY"}'))
    code, env = run(cli, capsys, monkeypatch, "--json", "add-payment-card", "--data-stdin")
    assert (code, env["outcome"]) == (0, "preview") and "SYNTHETIC_CANARY" not in json.dumps(env) and cli.calls == []


def test_help_never_claims_preview_only_for_confirmable_writes(cli):
    """Commands that execute with --confirm must not be labelled dry-run/preview only; browser-navigation GETs are the exception."""
    sub = next(a for a in cli.p._actions if isinstance(a, argparse._SubParsersAction))
    browser = {n for n, (m, _, mode) in cli.ACTIONS.items() if mode != "live" and m in ("GET", "HEAD")} | {"stripe-setup-intent"}
    wrong = [n for n, h in cli.HELP.items() if n not in browser and re.search(r"(dry-run|preview) only", h)]
    assert wrong == []
    assert "profile read" not in sub.choices["doctor"].description and "session" in sub.choices["doctor"].description
    assert "wallapop api --help" in cli.p.description


def test_live_request_refused_outside_a_mise_install(cli, monkeypatch, capsys):
    from cli_session import NotInstalled, installed
    monkeypatch.setattr(installed, "INSTALLS", Path("/nonexistent"))
    with pytest.raises(NotInstalled), cli.pace():
        cli.requests.get("https://example.invalid")
    assert cli.calls == [] and "not from a mise install" in capsys.readouterr().err


def test_a_run_builds_few_parsers(cli):
    sub = next(a for a in cli.p._actions if isinstance(a, argparse._SubParsersAction))
    cli.p.parse_args(["me"])
    assert sub.choices["me"]._todo is None and sum(q._todo is None for q in sub.choices.values()) < 10


@pytest.mark.parametrize("argv", [("listing", "delete", ""), ("delete", "a?b=1"), ("listing", "delete", ".."), ("follow", "a/b"), ("bulk-delete", "a", ""), ("offer", "--offer-id", "a#b", "--accept"), ("reply", "", "hola")])
def test_a_bad_id_is_a_usage_error_before_any_request(cli, capsys, monkeypatch, argv):
    code, env = run(cli, capsys, monkeypatch, "--json", *argv, "--confirm")
    assert (code, env["outcome"], cli.calls) == (2, "usage", []) and "is not an id" in env["error"]["message"]
