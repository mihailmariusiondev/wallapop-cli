"""Shared test setup."""
import importlib
import json
import sys
import types
from pathlib import Path

import pytest
import requests
from cli_session import installed, pacing

MODULES = ("base", "session", "market", "selling", "chats", "gated", "maintain", "cli")


@pytest.fixture(autouse=True)
def checkout_counts_as_installed(monkeypatch):
    """cli_session refuses live traffic outside a mise install; the suite never has any (sockets are disabled), so its checkout venv counts as one."""
    monkeypatch.setattr(installed, "INSTALLS", Path(installed.__file__).resolve().parent.parent)


@pytest.fixture(autouse=True)
def own_counts(monkeypatch, tmp_path):
    """The shared request count and its caps live under the real home: a test has its own."""
    monkeypatch.setattr(pacing, "COUNTS", tmp_path / "counts")
    monkeypatch.setattr(pacing, "CAPS", tmp_path / "caps.json")


class Resp:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self.body = status, {} if body is None else body
        self.headers = {"content-type": "application/json", **(headers or {})}
        self.text = json.dumps(self.body); self.content = self.text.encode()

    def json(self):
        return self.body


class Cli:
    """The package seen as one namespace: a name is read where it is defined, and set in every module that holds it. A run's flags live in base.run."""
    FLAGS = {"CONFIRM": "confirm", "JSON": "json"}

    def __init__(self):
        for name in [n for n in sys.modules if n.split(".")[0] == "wallapop_cli"]:
            del sys.modules[name]  # a fresh import: settings are read from the environment then
        self.__dict__["modules"] = [importlib.import_module(f"wallapop_cli.{m}") for m in MODULES]

    def __getattr__(self, name):
        if name in self.FLAGS:
            return getattr(self.modules[0].run, self.FLAGS[name])
        for m in self.modules:
            if name in m.__dict__:
                return m.__dict__[name]
        raise AttributeError(name)

    def __setattr__(self, name, value):
        if name in self.FLAGS:
            return setattr(self.modules[0].run, self.FLAGS[name], value)
        holders = [m.__dict__ for m in self.modules if name in m.__dict__] or [self.__dict__]
        for holder in holders:
            holder[name] = value

    def __delattr__(self, name):
        """monkeypatch's undo of a name read through the proxy: nothing to restore, the next test imports afresh."""


@pytest.fixture
def cli(tmp_path, monkeypatch):
    """A fresh CLI module per test (its globals collect previews), state in tmp, a recording transport and a fake login."""
    monkeypatch.setenv("WALLAPOP_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))  # never the real user config
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))  # nor the real default cookie jar
    monkeypatch.setenv("WALLAPOP_CHROME_PROFILE", str(tmp_path / "no-chrome"))
    monkeypatch.delenv("WALLAPOP_COOKIE_FILE", raising=False)
    monkeypatch.setenv("WALLAPOP_PUBNUB_PUB", "pub"); monkeypatch.setenv("WALLAPOP_PUBNUB_SUB", "sub")
    m = Cli()
    m.calls, m.reply = [], lambda method, url: Resp()

    def request(self, method, url, **kw):
        m.calls.append((method.upper(), url))
        return m.reply(method.upper(), url)
    monkeypatch.setattr(requests.Session, "request", request)
    m.real_login, m.login = m.login, lambda source=None: requests.Session()
    m.time = types.SimpleNamespace(sleep=lambda s: None, time=__import__("time").time)
    return m
