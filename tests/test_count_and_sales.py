"""The shared request count, and the two sale writes of the task layer: rejecting a request and turning shipping off."""
import json

from test_cli import run
from test_tasks import EDIT_VIEW, FORM, routes


def counted(tmp_path):
    path = tmp_path / "counts/wallapop.json"
    return len(json.loads(path.read_text())) if path.exists() else 0


def test_every_live_request_is_counted_and_a_preview_is_not(cli, capsys, monkeypatch, tmp_path):
    assert run(cli, capsys, monkeypatch, "--json", "delivery-cancel", "req1")[0] == 0 and counted(tmp_path) == 0
    routes(cli, {"/messages/unread": {"unread_counter": 3}})
    assert run(cli, capsys, monkeypatch, "--json", "unread")[0] == 0 and counted(tmp_path) == len(cli.calls) > 0


def test_a_count_that_cannot_be_used_sends_nothing_and_says_so(cli, capsys, monkeypatch, tmp_path):
    (tmp_path / "caps.json").write_text("not json")
    code, env = run(cli, capsys, monkeypatch, "--json", "--confirm", "listing", "delete", "it1")
    assert code == 1 and "nothing was sent" in env["error"]["message"] and cli.calls == [] and env["error"].get("write_happened") in (None, False)


def test_ship_reject_previews_then_sends_the_status(cli, capsys, monkeypatch):
    code, env = run(cli, capsys, monkeypatch, "--json", "ship", "req1", "--reject")
    assert (code, env["outcome"], cli.calls) == (0, "preview", [])
    assert env["data"]["requests"][0]["method"] == "PATCH" and env["data"]["requests"][0]["url"].endswith("/api/v3/delivery/seller/requests/req1")
    assert env["data"]["requests"][0]["body"] == {"status": "rejected"}
    code, env = run(cli, capsys, monkeypatch, "--json", "--confirm", "ship", "req1", "--reject")
    assert (code, env["ok"]) == (0, True) and cli.calls == [("PATCH", cli.API + "/api/v3/delivery/seller/requests/req1")]
    assert run(cli, capsys, monkeypatch, "--json", "ship", "req1", "--reject", "--mode", "POST_OFFICE")[0] == 2


def test_listing_edit_turns_shipping_off(cli, capsys, monkeypatch):
    code, env = run(cli, capsys, monkeypatch, "--json", "listing", "edit", "it1", "--no-shipping")
    assert (code, env["outcome"], cli.calls) == (0, "preview", [])
    assert env["data"]["requests"][0]["body"]["delivery"] == {"allowed_by_user": False}
    routes(cli, {"/edit": EDIT_VIEW, "/upload/components": FORM})
    sent, call = [], cli.call

    def capture(session, method, path, **kwargs):
        if method == "PUT":
            sent.append(kwargs["json"])
            return {"id": "it1"}
        return call(session, method, path, **kwargs)
    monkeypatch.setattr(cli, "call", capture)
    assert run(cli, capsys, monkeypatch, "--json", "--confirm", "listing", "edit", "it1", "--no-shipping")[0] == 0
    body, = sent
    assert body["delivery"]["allowed_by_user"] is False and body["attributes"]["title"] == "Old title"
