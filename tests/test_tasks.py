"""Task layer (the front door): help, the `api` layer, composites on fixtures, write tasks previewing without sending."""
import json
import os
import sys
import time
from urllib.parse import parse_qs

import pytest
import requests

from test_cli import DOCS, Resp, cli, fixture_body, run  # noqa: F401  (cli is a fixture)

EDIT_VIEW = {"id": "it1", "taxonomy": [{"id": "100"}, {"id": "12485"}], "location": {"latitude": 40.4, "longitude": -3.7},
             "shipping": {"user_allows_shipping": True, "cost_configuration_id": "cc1"}, "type_attributes": {"up_to_kg": {"value": "2.0"}},  # the edit view answers a string
             "images": [{"id": "p1"}, {"id": "p2"}]}
FORM = {"components": [{"id": "photos", "type": "custom", "data": {"type": "photo", "photos": []}},
                       {"id": "title", "type": "text_input", "data": {"value": "Old title"}},
                       {"id": "description", "type": "text_area", "data": {"value": "Old text"}},
                       {"id": "condition", "type": "dropdown", "data": {"value": [{"id": "good", "title": "Good"}], "is_multiple": False}},
                       {"id": "price_amount", "type": "text_input", "data": {"value": "50"}}]}


def routes(cli, table):
    """Answer by URL substring; anything else is an empty 200."""
    cli.reply = lambda method, url: next((Resp(200, body) for key, body in table.items() if key in url), Resp())


def test_top_help_lists_only_tasks(cli, capsys):
    text = cli.p.format_help()
    for name in ("inbox", "reply CONVERSATION_ID", "listing edit", "seller USER_ID", "wallapop api --help"):
        assert name in text
    for advanced in ("bizum-phone-add", "user-items-sold", "payment-intent-confirm", "bff-delivery"):
        assert advanced not in text
    sub = next(a for a in cli.p._actions if a.__class__.__name__ == "_SubParsersAction")
    for _, rows in cli.TASK_GROUPS:  # every advertised command exists
        for usage, _ in rows:
            words = usage.split()
            for name in words[0].split("|"):
                assert name in sub.choices, usage
            if words[0] == "listing":
                verbs = next(a for a in sub.choices["listing"]._actions if a.__class__.__name__ == "_SubParsersAction").choices
                assert set(words[1].split("|")) <= set(verbs), usage


def test_api_layer_lists_and_runs_endpoint_commands(cli, capsys, monkeypatch):
    code, env = run(cli, capsys, monkeypatch, "--json", "api", "--help")
    assert code == 0 and "bizum-phone-add" in env["data"] and "inbox" not in env["data"] and len(env["data"]) > 300
    for name in ("payments-c2b-stripe-customer-session-key", "payments-cards-tokenizer-information"):
        assert name not in env["data"]
        for argv in ((name,), ("api", name)):
            removed_code, removed = run(cli, capsys, monkeypatch, "--json", *argv, "--help")
            assert (removed_code, removed["outcome"]) == (2, "usage")
    assert cli.calls == []
    code, env = run(cli, capsys, monkeypatch, "--json", "api", "reserve", "it1", "--clear")
    old = env["data"]["requests"]
    code2, env = run(cli, capsys, monkeypatch, "--json", "listing", "unreserve", "it1")
    assert code == code2 == 0 and env["data"]["requests"][-1] == old[-1] and cli.calls == []  # PREVIEWS accumulates within one loaded module


@pytest.mark.parametrize("verb,method,path", [("reserve", "PUT", "/it1/reserve"), ("unreserve", "PUT", "/it1/reserve"), ("sold", "PUT", "/it1/sold"),
                                              ("pause", "PUT", "/it1/inactivate"), ("resume", "PUT", "/it1/activate"), ("renew", "PUT", "/it1/reactivate"), ("delete", "DELETE", "/it1")])
def test_listing_state_verbs_preview(cli, capsys, monkeypatch, verb, method, path):
    code, env = run(cli, capsys, monkeypatch, "--json", "listing", verb, "it1")
    req = env["data"]["requests"]
    assert (code, env["outcome"]) == (0, "preview") and len(req) == 1 and req[0]["method"] == method and req[0]["url"].endswith("/api/v3/items" + path)
    assert cli.calls == []


@pytest.mark.parametrize("verb,action", [("pause", "inactivate"), ("resume", "activate")])
@pytest.mark.parametrize("featured", [False, True])
def test_listing_pause_checks_pro_and_resume_uses_native_put(cli, capsys, monkeypatch, verb, action, featured):
    request = cli.call
    payloads = []

    def record(session, method, path, **kwargs):
        if method == "PUT":
            payloads.append(kwargs["json"])
        return request(session, method, path, **kwargs)

    monkeypatch.setattr(cli, "call", record)
    cli.reply = lambda *_: Resp(200, {"id": "example", "featured": featured})
    code, env = run(cli, capsys, monkeypatch, "--json", "listing", verb, "it1", "--confirm")
    expected = [("GET", cli.API + "/api/v3/users/me")] if verb == "pause" else []
    if featured or verb == "resume":
        assert (code, env["outcome"]) == (0, "ok")
        expected.append(("PUT", cli.API + "/api/v3/items/it1/" + action))
        assert payloads == [{}]
    else:
        assert (code, env["outcome"]) == (4, "not_available")
        assert "not available for this account" in env["error"]["message"]
        assert not env["error"]["write_happened"] and not env["error"]["retryable"]
        assert not payloads
    assert cli.calls == expected


def test_listing_resume_forbidden_keeps_clear_error_and_cooldown(cli, capsys, monkeypatch):
    cli.reply = lambda *_: Resp(403)
    code, env = run(cli, capsys, monkeypatch, "--json", "listing", "resume", "it1", "--confirm")
    assert (code, env["outcome"]) == (5, "halted")
    assert env["error"]["http"] == 403 and not env["error"]["write_happened"]
    assert "not available for this account" in env["error"]["message"]
    assert cli.halt_until() > cli.time.time()
    assert cli.calls == [("PUT", cli.API + "/api/v3/items/it1/activate")]


def test_listing_photo_and_create_preview(cli, capsys, monkeypatch, tmp_path):
    photo = tmp_path / "a.jpg"; photo.write_bytes(b"x")
    for argv in (["photo-add", "it1", str(photo), "--order", "1"], ["photo-delete", "it1", "p1"], ["create", str(photo), "--data", '{"attributes": {"title": "x"}}']):
        code, env = run(cli, capsys, monkeypatch, "--json", "listing", *argv)
        assert (code, env["outcome"]) == (0, "preview"), argv
    assert cli.calls == []


def test_listing_edit_previews_offline(cli, capsys, monkeypatch):
    code, env = run(cli, capsys, monkeypatch, "--json", "listing", "edit", "it1", "--price", "45")
    assert (code, env["outcome"]) == (0, "preview") and cli.calls == []
    req = env["data"]["requests"][0]
    assert req["method"] == "PUT" and req["url"].endswith("/api/v3/items/it1")
    assert req["body"] == {"attributes": {"price_amount": 45.0}} and env["data"]["deferred"]
    assert run(cli, capsys, monkeypatch, "--json", "listing", "edit", "it1")[0] == 2
    assert cli.calls == []


def test_listing_edit_builds_full_update_before_sending(cli, capsys, monkeypatch):
    routes(cli, {"/edit": EDIT_VIEW, "/upload/components": FORM})
    requests = []
    call = cli.call

    def capture(session, method, path, **kwargs):
        if method == "PUT":
            requests.append(kwargs["json"])
            return {"id": "it1"}
        return call(session, method, path, **kwargs)

    monkeypatch.setattr(cli, "call", capture)
    args = cli.p.parse_args(["listing", "edit", "it1", "--price", "45"])
    cli.CONFIRM = True
    cli.listing_edit(cli.LazySession(), args)
    assert [method for method, _ in cli.calls] == ["GET", "POST"]
    body, = requests
    assert body["attributes"] == {"title": "Old title", "description": "Old text", "condition": "good", "price_amount": 45.0}
    assert body["category_leaf_id"] == "12485" and body["pictures"] == [{"id": "p1", "order": 0}, {"id": "p2", "order": 1}]
    assert body["delivery"] == {"allowed_by_user": True, "cost_configuration_id": "cc1", "max_weight_kg": 2}
    assert type(body["delivery"]["max_weight_kg"]) is int  # Wallapop answered HTTP 400 (empty body) to the string "2.0" on 18/12/2026
    assert body["location"]["approximated"] is False
    routes(cli, {"/edit": EDIT_VIEW, "/upload/components": {"components": FORM["components"][:2]}})
    with pytest.raises(cli.CliError, match="price_amount"):
        cli.listing_edit(cli.LazySession(), args)
    assert requests == [body]


def test_reply_previews_offline_in_both_forms(cli, capsys, monkeypatch):
    code, env = run(cli, capsys, monkeypatch, "--json", "reply", "conv-1", "hola, sigue disponible?")
    assert (code, env["outcome"]) == (0, "preview") and cli.calls == []
    req = env["data"]["requests"][0]
    assert "/%7Bchannel%7D/" in req["url"] and "hola" in req["url"] and env["data"]["deferred"]
    code, env = run(cli, capsys, monkeypatch, "--json", "reply", "conv-1", "chan-1", "me-1", "them", "hola")
    assert (code, env["outcome"]) == (0, "preview") and cli.calls == []
    assert "/chan-1/" in env["data"]["requests"][-1]["url"] and "deferred" not in env["data"]
    assert run(cli, capsys, monkeypatch, "--json", "reply", "conv-1", "hola", "que")[0] == 2


def test_reply_resolves_participants_at_execution(cli):
    routes(cli, {"/conversation/": {**fixture_body(cli, "chat.json"), "channel": "chan-1", "with_user": {"hash": "them", "name": "Example"}}, "/users/me": {"id": "me-1"}})
    args = cli.p.parse_args(["reply", "conv-1", "hola"])
    cli.CONFIRM = True
    cli.reply_args(cli.LazySession(), args)
    assert (args.channel, args.to_user, args.from_user) == ("chan-1", "them", "me-1")
    assert [method for method, _ in cli.calls] == ["GET", "GET"]


def test_inbox_composes_chats_and_unread(cli, capsys, monkeypatch):
    chats = fixture_body(cli, "chats.json")
    routes(cli, {"/bff/messaging/inbox": chats, "/messages/unread": {"unread_counter": 3}})
    code, env = run(cli, capsys, monkeypatch, "--json", "inbox")
    assert code == 0 and env["data"]["unread"] == 3 and len(env["data"]["chats"]) == len(chats["conversations"])
    assert set(env["data"]["chats"][0]) == {"id", "with", "with_id", "item", "unread", "last_at", "last_from", "last_type", "last", "role"}
    code, env = run(cli, capsys, monkeypatch, "--json", "inbox", "--unread")
    assert all(r["unread"] for r in env["data"]["chats"])


def test_chats_chat_unread_layout_unchanged(cli, capsys, monkeypatch):
    """Scripts that call `chats`, `chat` and `unread` read these exact keys: the layout is a compatibility contract."""
    routes(cli, {"/bff/messaging/inbox": fixture_body(cli, "chats.json"), "/messages/unread": {"unread_counter": 2}, "/conversation/": fixture_body(cli, "chat.json")})
    code, env = run(cli, capsys, monkeypatch, "--json", "chats", "-n", "30")
    assert code == 0 and isinstance(env["data"], list) and "role" not in env["data"][0]
    code, env = run(cli, capsys, monkeypatch, "--json", "unread")
    assert env["data"] == {"unread_counter": 2}
    code, env = run(cli, capsys, monkeypatch, "--json", "chat", "c1", "-n", "5")
    assert set(env["data"]) == {"with", "with_id", "item", "item_id", "channel", "messages", "truncated", "next_cursor"}


def test_seller_and_listing_show_compose_reads(cli, capsys, monkeypatch):
    routes(cli, {"/reviews/summary": {"stars": 5}, "/counters": {"views": 4}, "/u1/items": {"data": [{"id": "a", "title": "t", "price": {"amount": 3}}]}, "/users/u1": {"id": "u1"}, "/api/v3/items/it1": {**fixture_body(cli, "item.json"), "id": "it1"}})
    code, env = run(cli, capsys, monkeypatch, "--json", "seller", "u1")
    assert code == 0 and env["data"]["user"] == {"id": "u1"} and env["data"]["reviews"] == {"stars": 5} and env["data"]["items"][0]["id"] == "a"
    code, env = run(cli, capsys, monkeypatch, "--json", "listing", "show", "it1")
    assert code == 0 and env["data"]["counters"] == {"views": 4} and env["data"]["item"]["id"] == "it1"
    assert {m for m, _ in cli.calls} == {"GET"}


def test_listings_sold_and_deliveries_buyer_paths(cli, capsys, monkeypatch):
    routes(cli, {"/user/items": {"data": []}, "/ongoing/": {"ongoing_deliveries": []}})
    run(cli, capsys, monkeypatch, "--json", "listings", "--sold")
    run(cli, capsys, monkeypatch, "--json", "deliveries", "--buyer")
    run(cli, capsys, monkeypatch, "--json", "deliveries")
    urls = [u for _, u in cli.calls]
    assert urls[0].endswith("/api/v3/user/items/sold") and urls[1].endswith("/as_buyer") and urls[2].endswith("/as_seller")


NOW = int(time.time() * 1000)
SALES = {"sales": [
    {"id": "sale-open", "type": "SHIPPING", "item_id": "111", "item": {"id": "111", "hash": "itemopen", "title": "Open"}, "user": {"hash": "buyer1"}, "finished_at": NOW, "transaction_status": "SUCCEEDED"},
    {"id": "sale-done", "type": "SHIPPING", "item_id": "222", "item": {"id": "222", "hash": "itemdone", "title": "Done"}, "user": {"hash": "buyer2"}, "finished_at": NOW - 1},
    {"id": "sale-outside", "type": "SOLD_OUTSIDE", "item_id": "333", "item": {"id": "333", "hash": "itemout", "title": "Out"}, "user": None, "finished_at": NOW - 2},
    {"id": "sale-old", "type": "SHIPPING", "item_id": "444", "item": {"id": "444", "hash": "itemold", "title": "Old"}, "user": {"hash": "buyer3"}, "finished_at": NOW - 90 * 86400000}]}
BOUGHT = {"sales": [{"id": "buy-open", "type": "F2F", "item_id": "555", "item": {"id": "555", "hash": "itembuy", "title": "Bought"}, "user": {"hash": "seller1"}, "finished_at": NOW - 3}]}


def sales_routes(cli):
    chat = fixture_body(cli, "chat.json")
    """Sale 'sale-done' already carries my review, 'sale-outside' answers 404 (nothing to review), the other two are open."""
    def reply(method, url):
        if "/reviews/sales/sale-outside" in url: return Resp(404)
        for key, body in {"/as_seller": SALES, "/as_buyer": BOUGHT, "/users/me": {"id": "me-1"},
                          "/reviews/sales/sale-done": [{"id": "r1", "from_user_id": "me-1"}], "/reviews/sales/": [{"id": "r2", "from_user_id": "them"}],
                          "/create-review": {"to_user": {"user_id": "u1", "name": "Pat X."}},
                          "/conversation/chat-1": {**chat, "item": {**chat["item"], "id": "111", "hash": "itemopen"}}}.items():
            if key in url: return Resp(200, body)
        return Resp(500)  # any other id (a delivery request, say) is no chat
    cli.reply = reply


def test_pending_reviews_lists_open_sales_of_both_sides_with_the_sale_id(cli, capsys, monkeypatch):
    sales_routes(cli)
    code, env = run(cli, capsys, monkeypatch, "--json", "pending-reviews")
    assert code == 0 and env["unchecked"] == 0
    assert [(r["sale_id"], r["role"], r["type"], r["item_id"], r["with"], r["with_id"]) for r in env["data"]] == [
        ("sale-open", "seller", "SHIPPING", "itemopen", "Pat X.", "u1"), ("buy-open", "buyer", "F2F", "itembuy", "Pat X.", "u1")]
    assert all(m == "GET" for m, _ in cli.calls)


@pytest.mark.parametrize("ident", ["sale-open", "111", "itemopen", "chat-1"])
def test_review_create_resolves_sale_item_and_chat_ids_without_writing(cli, capsys, monkeypatch, ident):
    sales_routes(cli)
    code, env = run(cli, capsys, monkeypatch, "--json", "review-create", ident, "--stars", "4")
    body = env["data"]["requests"][0]["body"]
    assert (code, env["outcome"], body["sale_id"], body["rating"]) == (0, "preview", "sale-open", 80)
    assert all(m == "GET" for m, _ in cli.calls)  # the preview only reads


def test_review_create_refuses_a_non_sale_id_with_the_way_to_the_sale_id(cli, capsys, monkeypatch):
    sales_routes(cli)
    code, env = run(cli, capsys, monkeypatch, "--json", "review-create", "delivery-request-9", "--stars", "5")
    assert (code, env["outcome"]) == (2, "usage") and "pending-reviews" in env["error"]["hint"] and env["data"] is None
    assert all(m == "GET" for m, _ in cli.calls)


@pytest.mark.parametrize("status,headers", [(429, {"Retry-After": "60"}), (200, {"cf-mitigated": "challenge"})])
def test_reply_blocked_after_publish_is_unconfirmed(cli, capsys, monkeypatch, status, headers):
    """04/12/2026: PubNub answered the publish with a block-class status, the message landed, and the CLI said halted/write_happened false."""
    table = {"/conversation/": {**fixture_body(cli, "chat.json"), "channel": "chan-1", "with_user": {"hash": "them", "name": "Example"}},
             "/users/me": {"id": "me-1"}, "/instant-messaging/token": {"token": "t"}}
    cli.reply = lambda method, url: Resp(status, headers=headers) if "pndsn.com" in url else next(Resp(200, b) for k, b in table.items() if k in url)
    code, env = run(cli, capsys, monkeypatch, "--json", "--confirm", "reply", "conv-1", "hola")
    assert (code, env["outcome"]) == (6, "unconfirmed") and env["error"]["write_happened"] == "unknown"
    assert not env["error"]["retryable"] and "read" in env["error"]["next_step"]
    assert cli.halt_until() > cli.time.time()  # the cool-down is still stored for later commands
    sent = len(cli.calls); cli.STAGES.clear()  # a new process starts with no sent writes
    assert run(cli, capsys, monkeypatch, "--json", "--confirm", "reply", "conv-1", "hola")[0] == 5 and len(cli.calls) == sent


@pytest.mark.parametrize("argv", [("listing", "sold", "it1"), ("offer", "--offer-id", "o1", "--accept"), ("favorite", "it1")])
def test_a_write_answered_403_is_unconfirmed(cli, capsys, monkeypatch, argv):
    """A 403 has come back for a change that was applied. Only pause and resume have a 403 known to be a refusal."""
    cli.reply = lambda *_: Resp(403, headers={"Retry-After": "60"})
    code, env = run(cli, capsys, monkeypatch, "--json", "--confirm", *argv)
    error = env["error"]
    assert (code, env["outcome"], error["code"], error["write_happened"], error["retryable"]) == (6, "unconfirmed", "upstream", "unknown", False)
    assert "wait until" in error["next_step"] and "wallapop item ID" in error["next_step"] and len(cli.calls) == 1
    cli.STAGES.clear()  # a new process
    code, env = run(cli, capsys, monkeypatch, "--json", "--confirm", *argv)
    assert (code, env["error"]["write_happened"], len(cli.calls)) == (5, False, 1)  # the cool-down was already running: nothing was sent


def test_reply_publish_401_challenge_is_unconfirmed_and_halts_an_hour(cli, capsys, monkeypatch):
    table = {"/conversation/": {**fixture_body(cli, "chat.json"), "channel": "chan-1", "with_user": {"hash": "them", "name": "Example"}},
             "/users/me": {"id": "me-1"}, "/instant-messaging/token": {"token": "t"}}
    def reply(method, url):
        if "pndsn.com" not in url: return next(Resp(200, b) for k, b in table.items() if k in url)
        r = Resp(401); r.headers = {"cf-mitigated": "challenge"}; return r
    cli.reply = reply
    code, env = run(cli, capsys, monkeypatch, "--json", "--confirm", "reply", "conv-1", "hola")
    assert (code, env["error"]["write_happened"]) == (6, "unknown")
    assert 3500 < cli.halt_until() - time.time() <= 3600


@pytest.mark.parametrize("status,headers,body,seconds", [
    (429, {}, None, 3600), (403, {"cf-mitigated": "challenge"}, None, 3600),
    (403, {"content-type": "text/html"}, "<html>blocked</html>", 3600), (403, {}, {"code": "forbidden"}, 60), (403, {}, "", 60),
    (403, {}, "error code: 1020", 3600), (403, {}, {"url": "https://geo.example.test/captcha/"}, 3600)])
@pytest.mark.parametrize("argv", [("me",), ("--confirm", "listing", "sold", "it1")])
def test_a_block_halts_an_hour_and_an_api_refusal_a_minute(cli, capsys, monkeypatch, argv, status, headers, body, seconds):
    answer = Resp(status, body, headers)
    answer.text = body if isinstance(body, str) else answer.text
    cli.reply = lambda *_: answer
    assert run(cli, capsys, monkeypatch, "--json", *argv)[0] == (6 if "--confirm" in argv else 5)
    assert seconds - 30 < cli.halt_until() - time.time() <= seconds


def test_an_image_address_keeps_no_token(cli):
    assert cli.redact({"original": "https://cdn.example.test/a.jpg?token=abc123"})["original"] == "https://cdn.example.test/a.jpg?token=[REDACTED]"


def test_item_json_prints_the_ad_as_written(cli, capsys, monkeypatch):
    ad = fixture_body(cli, "item.json")
    ad["title"]["original"], ad["description"]["original"] = "Micro SD card: 128GB", "Sin session: nueva"
    cli.reply = lambda method, url: Resp(200, ad)
    code, env = run(cli, capsys, monkeypatch, "--json", "item", "it1")
    assert (code, env["data"]["title"]["original"], env["data"]["description"]["original"]) == (0, "Micro SD card: 128GB", "Sin session: nueva")


def test_people_s_words_are_not_censored(cli, capsys, monkeypatch):
    chat = fixture_body(cli, "chat.json")
    chat["messages"]["messages"][0].update(type="text", text="la micro sd card: 128GB?")
    cli.reply = lambda method, url: Resp(200, chat)
    code, env = run(cli, capsys, monkeypatch, "--json", "chat", "conv-1")
    assert code == 0 and "la micro sd card: 128GB?" in [m["text"] for m in env["data"]["messages"]]
    assert cli.redact({"token": "abc", "url": "https://x.invalid/?token=abc"}) == {"token": "[REDACTED]", "url": "https://x.invalid/?token=[REDACTED]"}
    monkeypatch.setattr(sys, "argv", ["wallapop", "chat", "conv-1"])
    cli.main()
    assert "la micro sd card: 128GB?" in capsys.readouterr().out
    code, env = run(cli, capsys, monkeypatch, "--json", "--fields", "text", "chat", "conv-1")
    assert code == 0 and all(set(m) == {"text"} for m in env["data"]["messages"])


def test_the_web_version_is_read_once_a_day(cli, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "STATE", str(tmp_path))
    sent = []
    monkeypatch.setattr(cli.requests, "get", lambda url, **kw: sent.append(url) or Resp(200, {"version": "8.1.0", "appId": "web"}))
    assert cli.app_version(86400)["app_version"] == cli.app_version(86400)["app_version"] == "810" and len(sent) == 1
    os.utime(tmp_path / "version.json", (time.time() - 90000,) * 2)
    cli.app_version(86400)
    assert len(sent) == 2


def test_a_missing_ad_is_not_worth_a_retry(cli, capsys, monkeypatch):
    for status, retryable in ((404, False), (502, True)):
        cli.reply = lambda method, url: Resp(status)
        code, env = run(cli, capsys, monkeypatch, "--json", "item", "it1")
        assert (code, env["error"]["retryable"]) == (4, retryable)


def test_pending_reviews_says_when_the_sites_first_page_is_not_all(cli, capsys, monkeypatch):
    sales_routes(cli)
    whole = cli.reply
    recent = {"sales": SALES["sales"][:2], "next_page": "p2"}
    cli.reply = lambda method, url: Resp(200, recent) if "/as_seller" in url else whole(method, url)
    code, env = run(cli, capsys, monkeypatch, "--json", "pending-reviews")
    assert code == 0 and env["truncated"] is True and [r["sale_id"] for r in env["data"]] == ["sale-open", "buy-open"]


def test_reply_publish_403_is_unconfirmed_without_cooldown(cli, capsys, monkeypatch):
    """04/12/2026: PubNub answered 403 (no Retry-After, so the default halt), the message landed. The web app counts that 403 as sent."""
    table = {"/conversation/": {**fixture_body(cli, "chat.json"), "channel": "chan-1", "with_user": {"hash": "them", "name": "Example"}},
             "/users/me": {"id": "me-1"}, "/instant-messaging/token": {"token": "t"}}
    cli.reply = lambda method, url: Resp(403) if "pndsn.com" in url else next(Resp(200, b) for k, b in table.items() if k in url)
    code, env = run(cli, capsys, monkeypatch, "--json", "--confirm", "reply", "conv-1", "hola")
    assert (code, env["outcome"], env["error"]["write_happened"], env["error"]["http"]) == (6, "unconfirmed", "unknown", 403)
    assert cli.halt_until() == 0  # no cool-down: the next reply in a batch is not halted


def test_dispute_reads_summary_from_tracking_deeplink_and_accept_previews(cli, capsys, monkeypatch):
    link = "wallapop://selfservice/dispute?t=tx1&d=dp1&b=false"
    routes(cli, {"/transaction-tracking": {"shipping_status": {"actions": [{"action": {"action_type": "deeplink", "payload": {"link_url": link}}}]}},
                 "/disputes/dp1/summary": {"id": "dp1", "status": "created", "description": "no enciende", "delivery_return_info": None}})
    code, env = run(cli, capsys, monkeypatch, "--json", "dispute", "req1")
    assert code == 0 and env["data"]["status"] == "created"
    assert cli.calls[-1][1].endswith("/bff/delivery/self_service/disputes/dp1/summary")
    code, env = run(cli, capsys, monkeypatch, "--json", "dispute-accept", "dp1")
    assert code == 0 and env["outcome"] == "preview" and env["data"]["requests"][0]["method"] == "PATCH"
    code, _ = run(cli, capsys, monkeypatch, "--json", "dispute-escalate", "dp1", "corto")
    assert code == 2


def test_ship_lists_the_options_and_sends_the_webs_own_choice(cli, capsys, monkeypatch):
    mode = lambda name, carrier, **det: {"drop_off_mode": name, f"{name.lower()}_details": {"carrier": carrier, "last_address_used": None, "selection_required": False, **det}, "seller_costs": {"amount": 0.0, "currency": "EUR"}, "restrictions": "small"}
    offers = [mode("POST_OFFICE", "EXAMPLE_POST"), mode("HOME_PICKUP", "EXAMPLE_VAN"), mode("HOME_PICKUP", "EXAMPLE_BIKE"), mode("CLICK_AND_COLLECT", "EXAMPLE_BOX", selection_required=True)]
    routes(cli, {"/carrier-drop-off-mode/request/req1": {"drop_off_modes": offers}})
    code, env = run(cli, capsys, monkeypatch, "--json", "ship", "req1")
    assert code == 0 and [(m["mode"], m["carrier"], m["seller_cost"]) for m in env["data"]][:2] == [("POST_OFFICE", "EXAMPLE_POST", 0.0), ("HOME_PICKUP", "EXAMPLE_VAN", 0.0)]
    code, env = run(cli, capsys, monkeypatch, "--json", "ship", "req1", "--mode", "POST_OFFICE")
    sent = env["data"]["requests"][0]
    wanted = json.loads((DOCS / "fixtures/accept-seller-delivery-request.json").read_text())["request"]
    assert (code, env["outcome"], sent["method"]) == (0, "preview", wanted["method"]) and sent["url"].endswith("/api/v3/delivery/seller/requests/req1/accept")
    assert sent["body"].keys() == wanted["body"].keys() and (sent["body"]["drop_off_mode"], sent["body"]["carrier"]) == (wanted["body"]["drop_off_mode"], "EXAMPLE_POST")
    assert all(method == "GET" for method, *_ in cli.calls)
    assert run(cli, capsys, monkeypatch, "--json", "ship", "req1", "--mode", "HOME_PICKUP", "--carrier", "EXAMPLE_BIKE")[1]["data"]["requests"][-1]["body"]["carrier"] == "EXAMPLE_BIKE"
    for argv in (("--mode", "HOME_PICKUP"), ("--mode", "POST_OFFICE", "--carrier", "OTHER"), ("--mode", "CLICK_AND_COLLECT"), ("--carrier", "EXAMPLE_POST")):
        code, env = run(cli, capsys, monkeypatch, "--json", "ship", "req1", *argv)
        assert code == 2 and env["outcome"] == "usage"


def test_hints_aliases_and_fields(cli, capsys, monkeypatch):
    for argv, fix in ((("--json", "listin"), "Did you mean `wallapop --json listing`?"), (("--json", "listings", "--sol"), "Did you mean `wallapop --json listings --sold`?"),
                      (("--json", "listing", "lst"), "Did you mean `wallapop --json listing list`?"),
                      (("--json", "listing", "zzz"), "Run `wallapop listing --help`.")):
        code, env = run(cli, capsys, monkeypatch, *argv)
        assert code == 2 and env["error"]["next_step"] == fix and cli.calls == []
    routes(cli, {"/user/items": {"data": [{"id": "a", "title": "t"}]}})
    assert run(cli, capsys, monkeypatch, "--json", "listing", "list", "--amount", "1", "--fields", "id")[1]["data"] == [{"id": "a"}]
    code, env = run(cli, capsys, monkeypatch, "--json", "listings", "--fields", "idd")
    assert code == 2 and "Did you mean 'id'?" in env["error"]["next_step"]


def test_the_value_of_fields_is_not_the_command(cli, capsys, monkeypatch):
    routes(cli, {"/user/items": {"data": [{"id": "a", "title": "t"}]}})
    for argv in (("--fields", "id", "api", "listings"), ("api", "--fields", "id", "listings"), ("--fields=id", "api", "listings"), ("api", "listings", "--fields", "id")):
        code, env = run(cli, capsys, monkeypatch, "--json", *argv)
        assert (code, env["data"]) == (0, [{"id": "a"}]), argv


@pytest.mark.parametrize("argv", [("search", "x", "-n", "1"), ("api", "calls"), ("api", "bff-messaging-archived")])
def test_a_repeated_param_sends_every_value(cli, capsys, monkeypatch, argv):
    sent = []

    def request(self, method, url, **kw):
        sent.append(requests.Request(method, url, params=kw.get("params")).prepare().url)
        return Resp(200, fixture_body(cli, "search.json") if "/search/" in url else [])
    monkeypatch.setattr(requests.Session, "request", request)
    monkeypatch.setattr(cli, "response_schema", lambda *_: None)
    code, _ = run(cli, capsys, monkeypatch, "--json", *argv, "--param", "brand=a", "--param", "order_by=closest", "--param", "brand=b c")
    query = parse_qs(sent[0].partition("?")[2])
    assert code == 0 and (query["brand"], query["order_by"]) == (["a", "b c"], ["closest"])


@pytest.mark.parametrize("argv", [("create-claim", "--header", "X-A=1", "--header", "x-a=2"), ("create-claim", "--form", "a=1", "--form", "a=2"),
                                  ("create-claim", "--file", f"a={__file__}", "--file", f"a={DOCS}/inventory.tsv"), ("profile-set", "--field", "gender=a", "--field", "gender=b")])
def test_a_key_given_twice_is_refused_not_dropped(cli, capsys, monkeypatch, argv):
    code, env = run(cli, capsys, monkeypatch, "--json", *argv)
    assert (code, env["outcome"], cli.calls) == (2, "usage", []) and "given twice" in env["error"]["message"]


def test_support_previews_both_requests_and_sends_nothing(cli, capsys, monkeypatch):
    code, env = run(cli, capsys, monkeypatch, "--json", "support", "hello support")
    reqs = env["data"]["requests"]
    assert (code, env["outcome"], cli.calls) == (0, "preview", [])
    assert [(r["method"], r["url"].split("?")[0].split(".com")[1]) for r in reqs] == [("GET", "/api/v3/ai-pg/chatbot"), ("POST", "/api/v3/ai-pg/chatbot/{chat_id}/message/query")]
    assert reqs[1]["body"] == {"query": "hello support"} and "platform=WEB" in reqs[0]["url"]


def test_support_confirm_opens_the_chat_then_sends_and_prints_the_reply(cli, capsys, monkeypatch):
    routes(cli, {"message/query": [{"chat_id": "c1", "author": "bot", "text": "an answer"}], "ai-pg/chatbot": [{"chat_id": "c1", "author": "bot", "text": "hi", "links": [], "actions": []}]})
    code, env = run(cli, capsys, monkeypatch, "--json", "support", "hello support", "--confirm")
    assert code == 0 and env["data"][0]["text"] == "an answer" and env["chat_id"] == "c1"
    assert [(m, u.split("?")[0].split(".com")[1]) for m, u in cli.calls if "ai-pg" in u] == [("GET", "/api/v3/ai-pg/chatbot"), ("POST", "/api/v3/ai-pg/chatbot/c1/message/query")]
    cli.calls.clear()
    code, env = run(cli, capsys, monkeypatch, "--json", "support", "again", "--chat", "c1", "--confirm")
    assert code == 0 and [m for m, u in cli.calls if "ai-pg" in u] == ["POST"]


@pytest.mark.parametrize("argv", [("support", "x" * 256), ("support", "   "), ("support", "q", "--chat", "a/b"),
                                  ("ask-support-chatbot", "c1", "--data", '{"query":"%s"}' % ("x" * 256)),
                                  ("create-support-ticket", "c1", "--data", '{"subject":"%s","description":"%s"}' % ("s" * 31, "d" * 100)),
                                  ("create-support-ticket", "c1", "--data", '{"subject":"ok","description":"too short"}'),
                                  ("create-support-ticket", "c1", "--data", '{"subject":"ok","description":"%s"}' % ("d" * 241))])
def test_support_limits_exit_2_before_any_request(cli, capsys, monkeypatch, argv):
    code, env = run(cli, capsys, monkeypatch, "--json", *argv, "--confirm")
    assert (code, env["outcome"], cli.calls) == (2, "usage", [])


def test_support_limits_accept_the_boundaries(cli, capsys, monkeypatch):
    for body in ('{"query":"%s"}' % ("x" * 255), '{"query":"x"}'):
        assert run(cli, capsys, monkeypatch, "--json", "ask-support-chatbot", "c1", "--data", body)[0] == 0
    body = '{"subject":"%s","description":"%s"}'
    for sub, desc in ((1, 60), (30, 240)):
        assert run(cli, capsys, monkeypatch, "--json", "create-support-ticket", "c1", "--data", body % ("s" * sub, "d" * desc))[0] == 0
    assert cli.calls == []


def test_4xx_shows_wallapops_body_or_says_it_was_empty(cli, capsys, monkeypatch):
    cli.reply = lambda *_: Resp(400, {"errors": [{"field": "delivery.max_weight_kg", "message": "must be a number"}]})
    code, env = run(cli, capsys, monkeypatch, "--json", "--confirm", "edit", "it1", "--data", "{}")
    assert code == 4 and "delivery.max_weight_kg" in env["error"]["message"] and "HTTP 400" in env["error"]["message"]

    def empty(method, url):
        r = Resp(400, headers={"Content-Length": "0", "X-B3-TraceId": "abc", "Set-Cookie": "session=SECRET"})
        r.text = ""
        return r
    cli.reply = empty
    code, env = run(cli, capsys, monkeypatch, "--json", "--confirm", "edit", "it1", "--data", "{}")
    message = env["error"]["message"]
    assert code == 4 and "HTTP 400 with an empty body" in message and "X-B3-TraceId: abc" in message and "SECRET" not in message


OFFER_ID = "00000000-0000-4000-8000-000000000001"
OFFER_CHAT = {"topic_id": "topic-1", "item": {"title": "Example"}, "with_user": {"hash": "them", "name": "Example"},
              "messages": {"messages": [{"type": "text", "timestamp": 2, "text": "hola"},
                                        {"type": "delivery_generic", "timestamp": 1, "text": "Example ha hecho una oferta de 5,00€.",
                                         "payload": json.dumps({"buttons": [{"action": f"https://example.com/app/chat/offer/{OFFER_ID}"}]})}]}}


def test_offer_previews_offline_and_checks_flags(cli, capsys, monkeypatch):
    code, env = run(cli, capsys, monkeypatch, "--json", "offer", "--offer-id", OFFER_ID, "--counter", "6")
    assert (code, env["outcome"]) == (0, "preview") and cli.calls == []
    req = env["data"]["requests"][0]
    assert req["method"] == "PATCH" and req["url"].endswith(f"/offers/{OFFER_ID}/offer-price")
    assert req["body"] == {"offer_price_amount": 6.0, "offer_price_currency": "EUR"}
    code, env = run(cli, capsys, monkeypatch, "--json", "offer", "--offer-id", OFFER_ID, "--decline")
    assert env["data"]["requests"][-1]["body"] == {"status": "DECLINED"}
    for bad in (["conv-1", "--accept", "--decline"], ["conv-1", "--offer-id", OFFER_ID, "--counter", "6.555"], ["conv-1", "--offer-id", OFFER_ID, "--counter", "0"], ["--accept"]):
        assert run(cli, capsys, monkeypatch, "--json", "offer", *bad)[0] == 2
    assert cli.calls == []


def test_offer_finds_the_id_in_the_offer_message_and_answers_it(cli, capsys, monkeypatch):
    routes(cli, {"/conversation/": OFFER_CHAT, "/offer-details": {"offer_info": {"price": {"value": "5.00 €"}, "items_price": {"value": "7.00 €"}, "items": []},
                 "offer_status": {"status": "Pending response", "actions": [{"title": "Accept", "state": "enabled", "action": {"action_type": "user_action", "payload": {"name": "accept_offer"}}}]},
                 "offer_analytics": {"offer_status": "PENDING", "offer_price": {"amount": 5.0}, "user_type": "seller"}}})
    code, env = run(cli, capsys, monkeypatch, "--json", "offer", "conv-1")
    assert code == 0 and env["data"]["offer_id"] == OFFER_ID and env["data"]["state"] == "PENDING" and env["data"]["actions"][0]["name"] == "accept_offer"
    assert not any("/chat/details" in url for _, url in cli.calls)  # the message link wins over the buyer-side lookup
    sent = []
    def request(self, method, url, **kw):
        sent.append((method.upper(), url.split(".com", 1)[1], kw.get("json")))
        return cli.reply(method.upper(), url)
    monkeypatch.setattr(cli.requests.Session, "request", request)
    cli.CONFIRM = True
    cli.offer(cli.LazySession(), cli.p.parse_args(["offer", "conv-1", "--offer-id", env["data"]["offer_id"], "--accept"]))
    assert [r for r in sent if r[0] != "GET"] == [("PATCH", f"/api/v3/delivery/offers/{OFFER_ID}/status", {"status": "ACCEPTED"})]


@pytest.mark.parametrize("answer", [["--accept"], ["--decline"], ["--counter", "6"]])
def test_an_offer_is_never_answered_without_the_id_the_user_read(cli, capsys, monkeypatch, answer):
    """A second offer that arrived after the user read the first one was the one accepted: the id was looked up at execution."""
    routes(cli, {"/conversation/": OFFER_CHAT, "/offers/": {}})
    for confirm in ([], ["--confirm"]):
        code, env = run(cli, capsys, monkeypatch, "--json", "offer", "conv-1", *answer, *confirm)
        assert (code, env["outcome"], env["error"]["write_happened"]) == (2, "usage", False)
        assert answer[0] in env["error"]["message"] and "--offer-id" in env["error"]["message"] and "wallapop offer conv-1" in env["error"]["next_step"]
    assert cli.calls == []


@pytest.mark.parametrize("answer", ["timeout", "503"])
def test_an_offer_answer_without_a_clear_reply_is_unconfirmed_and_sent_once(cli, capsys, monkeypatch, answer):
    def reply(method, url):
        if answer == "timeout" and method == "PATCH": raise cli.requests.Timeout()
        return Resp(503) if method == "PATCH" else Resp(200, {})
    cli.reply = reply
    code, env = run(cli, capsys, monkeypatch, "--json", "offer", "--offer-id", OFFER_ID, "--accept", "--confirm")
    assert (code, env["exit_code"], env["outcome"], env["error"]["write_happened"], env["error"]["retryable"]) == (6, 6, "unconfirmed", "unknown", False)
    assert env["error"]["next_step"].startswith("not confirmed") and [m for m, _ in cli.calls].count("PATCH") == 1


HTML = "<!DOCTYPE html><html><body>Maintenance</body></html>"


def body(text, ctype):
    r = Resp(200, headers={"content-type": ctype})
    r.text, r.content = text, text.encode()
    r.json = lambda: (_ for _ in ()).throw(ValueError("not json"))
    return r


@pytest.mark.parametrize("ctype", ["text/html; charset=utf-8", ""])
def test_a_write_answered_with_a_page_is_unconfirmed(cli, capsys, monkeypatch, ctype):
    cli.reply = lambda method, url: body(HTML, ctype) if method == "PATCH" else Resp(200, {})
    code, env = run(cli, capsys, monkeypatch, "--json", "offer", "--offer-id", OFFER_ID, "--accept", "--confirm")
    assert (code, env["outcome"]) == (6, "unconfirmed") and env["error"]["write_happened"] == "unknown"


@pytest.mark.parametrize("answer", [Resp(200, headers={"cf-mitigated": "challenge"}), Resp(200, {"error": "not now"}), Resp(302), Resp(204, {"errors": [{"code": "x"}]})])
def test_only_the_expected_answer_counts_as_done(cli, capsys, monkeypatch, answer):
    cli.reply = lambda *_: answer
    code, env = run(cli, capsys, monkeypatch, "--json", "listing", "sold", "it1", "--confirm")
    assert (code, env["outcome"], env["error"]["writes"][0]["landed"]) == (6, "unconfirmed", None)
    assert "wallapop listings" in env["error"]["next_step"]


def test_a_block_page_on_resume_is_no_clean_refusal(cli, capsys, monkeypatch):
    page = body(HTML, "text/html"); page.status_code = 403
    cli.reply = lambda *_: page
    code, env = run(cli, capsys, monkeypatch, "--json", "listing", "resume", "it1", "--confirm")
    assert (code, env["outcome"]) == (6, "unconfirmed")


def test_an_accepted_write_whose_output_fails_is_not_a_usage_error(cli, capsys, monkeypatch):
    cli.reply = lambda *_: Resp(200, [{"id": "it1"}])
    code, env = run(cli, capsys, monkeypatch, "--json", "listing", "sold", "it1", "--fields", "nope", "--confirm")
    assert (code, env["error"]["write_happened"]) == (6, "unknown")


def test_a_write_answered_in_plain_text_is_done(cli, capsys, monkeypatch):
    cli.reply = lambda method, url: body("OK", "text/plain") if method == "PATCH" else Resp(200, {})
    code, env = run(cli, capsys, monkeypatch, "--json", "offer", "--offer-id", OFFER_ID, "--accept", "--confirm")
    assert (code, env["ok"], cli.write_happened()) == (0, True, True)


def test_a_write_answered_with_nothing_labelled_html_is_done(cli, capsys, monkeypatch):
    cli.reply = lambda method, url: body("", "text/html") if method == "PATCH" else Resp(200, {})
    code, env = run(cli, capsys, monkeypatch, "--json", "offer", "--offer-id", OFFER_ID, "--accept", "--confirm")
    assert (code, env["ok"]) == (0, True)


def test_a_reply_answered_with_a_page_is_unconfirmed(cli, capsys, monkeypatch):
    table = {"/conversation/": {**fixture_body(cli, "chat.json"), "channel": "chan-1", "with_user": {"hash": "them", "name": "Example"}},
             "/users/me": {"id": "me-1"}, "/instant-messaging/token": {"token": "t"}}
    cli.reply = lambda method, url: body(HTML, "text/html") if "pndsn.com" in url else next(Resp(200, b) for k, b in table.items() if k in url)
    code, env = run(cli, capsys, monkeypatch, "--json", "--confirm", "reply", "conv-1", "hola")
    assert (code, env["outcome"]) == (6, "unconfirmed") and env["error"]["write_happened"] == "unknown"


def test_an_unclear_support_query_is_not_hidden_by_the_chat_that_opened(cli, capsys, monkeypatch):
    cli.reply = lambda method, url: Resp(503) if method == "POST" else Resp(200, [{"chat_id": "chat-1"}])
    code, env = run(cli, capsys, monkeypatch, "--json", "--confirm", "support", "where is my parcel")
    assert [w["landed"] for w in env["error"]["writes"]] == [True, None]
    assert (code, env["outcome"]) == (6, "unconfirmed") and env["error"]["write_happened"] == "unknown"


def test_pending_reviews_all_checks_every_sale(cli, capsys, monkeypatch):
    one = fixture_body(cli, "bff-sales-as-seller.json")["sales"][0]
    many = {"sales": [{**one, "id": f"sale-{n}", "user": {"hash": "buyer"}, "finished_at": int(time.time() * 1000) - n} for n in range(20)]}
    routes(cli, {"/as_seller": many, "/as_buyer": {"sales": []}, "/users/me": {"id": "me-1"}, "/reviews/sales/": [], "/create-review": {"to_user": {"name": "Pat"}}})
    code, env = run(cli, capsys, monkeypatch, "--json", "pending-reviews", "--days", "90")
    assert (code, len(env["data"]), env["unchecked"], env["truncated"]) == (0, 8, 12, True)
    code, env = run(cli, capsys, monkeypatch, "--json", "pending-reviews", "--all", "--days", "90")
    assert (code, len(env["data"]), env["unchecked"], env["truncated"]) == (0, 20, 0, False)


@pytest.mark.parametrize("link", ["wallapop://selfservice/dispute?t=tx1&b=false", "wallapop://selfservice/dispute?t=tx1&d=&b=false"])
def test_dispute_link_without_an_id_is_named_drift(cli, capsys, monkeypatch, link):
    track = fixture_body(cli, "bff-delivery-transaction-tracking.json")
    track["shipping_status"]["actions"][0]["action"]["payload"]["link_url"] = link
    routes(cli, {"/transaction-tracking": track})
    code, env = run(cli, capsys, monkeypatch, "--json", "dispute", "req1")
    assert (code, env["outcome"]) == (4, "drift") and "dispute id" in env["error"]["message"] and len(cli.calls) == 1


def test_inbox_is_quiet_about_absent_optional_fields_but_not_wrong_types(cli, capsys, monkeypatch):
    saved = fixture_body(cli, "chats.json")
    first = saved["conversations"][0]
    del first["messages"]["messages"][0]["from_self"]
    first["with_user"]["image_url"], first["with_user"]["slug"] = "", None
    routes(cli, {"/bff/messaging/inbox": saved, "/messages/unread": {"unread_counter": 0}})
    code, env = run(cli, capsys, monkeypatch, "--json", "inbox")
    assert code == 0 and "warnings" not in env
    code, env = run(cli, capsys, monkeypatch, "--json", "inbox", "--strict-drift")
    assert (code, env["outcome"]) == (4, "drift")
    first["with_user"]["blocked"] = "no"
    code, env = run(cli, capsys, monkeypatch, "--json", "inbox")
    assert code == 0 and len(env["warnings"]) == 1 and "with_user.blocked: expected boolean, got string" in env["warnings"][0]


@pytest.mark.parametrize("argv", [("listing", "sold"), ("sold",)])
def test_sold_to_a_buyer_records_the_in_person_sale_as_the_web_does(cli, capsys, monkeypatch, argv):
    saved = json.loads((DOCS / "fixtures" / "record-in-person-sale.json").read_text())["request"]
    item, buyer = saved["body"]["item_id"], saved["body"]["buyer_user_id"]
    sent = []
    call = cli.call
    monkeypatch.setattr(cli, "call", lambda s, method, path, **kw: sent.append(kw.get("json")) or call(s, method, path, **kw))
    code, env = run(cli, capsys, monkeypatch, "--json", *argv, item, "--buyer", buyer)
    req = env["data"]["requests"]
    assert (code, env["outcome"], len(req), cli.calls) == (0, "preview", 1, [])
    assert (req[0]["method"], req[0]["url"]) == (saved["method"], "https://" + saved["host"] + saved["path"])
    assert {**req[0]["body"], "sale_id": saved["body"]["sale_id"]} == saved["body"]
    code, env = run(cli, capsys, monkeypatch, "--json", *argv, item, "--buyer", buyer, "--confirm")
    assert code == 0 and cli.calls == [("POST", "https://api.wallapop.com/api/v3/sales")]  # one write, no separate "sold outside"
    assert env["data"]["sale_id"] == sent[-1]["sale_id"]


def test_sold_refuses_an_empty_buyer_instead_of_selling_outside(cli, capsys, monkeypatch):
    code, env = run(cli, capsys, monkeypatch, "--json", "listing", "sold", "it1", "--buyer", "", "--confirm")
    assert (code, env["outcome"], cli.calls) == (2, "usage", [])


def paged_sales(cli):
    """The saved seller list (it names a next page) as page 0, one more sale on page 1."""
    saved = fixture_body(cli, "bff-sales-as-seller.json")
    one, now = saved["sales"][0], int(time.time() * 1000)
    pages = [{"sales": [{**one, "id": "sale-new", "user": {"hash": "b"}, "finished_at": now}], "next_page": saved["next_page"]},
             {"sales": [{**one, "id": "sale-later", "item_id": "9", "user": {"hash": "b"}, "finished_at": now - 1}]}]

    call = cli.call

    def record(s, method, path, **kw):
        if "/as_seller" in path: cli.page = (kw.get("params") or {}).get("page", 0)
        return call(s, method, path, **kw)
    others = {"/as_buyer": {"sales": []}, "/users/me": {"id": "me-1"}, "/reviews/sales/": [], "/create-review": {}}
    cli.call, cli.page = record, 0
    cli.reply = lambda method, url: Resp(404) if "/conversation/" in url else Resp(200, pages[cli.page] if "/as_seller" in url else next(body for key, body in others.items() if key in url))


def test_pending_reviews_all_follows_the_sites_next_pages(cli, capsys, monkeypatch):
    paged_sales(cli)
    code, env = run(cli, capsys, monkeypatch, "--json", "pending-reviews")
    assert (code, [r["sale_id"] for r in env["data"]], env["truncated"]) == (0, ["sale-new"], True)
    code, env = run(cli, capsys, monkeypatch, "--json", "pending-reviews", "--all")
    assert (code, [r["sale_id"] for r in env["data"]], env["unchecked"], env["truncated"]) == (0, ["sale-new", "sale-later"], 0, False)


def test_review_create_finds_a_sale_of_a_later_page(cli, capsys, monkeypatch):
    paged_sales(cli)
    code, env = run(cli, capsys, monkeypatch, "--json", "review-create", "sale-later", "--stars", "5")
    assert (code, env["outcome"], env["data"]["requests"][0]["body"]["sale_id"]) == (0, "preview", "sale-later")
