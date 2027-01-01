"""Recorded read schemas, request failure guidance and access-token renewal."""

import base64
import json
import sys
from copy import deepcopy

import pytest
import requests
from conftest import Resp
from test_cli import run


def bearer(exp):
    claim = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).decode().rstrip("=")
    return {"Authorization": f"Bearer header.{claim}.signature"}


def test_renewal_before_expiry_and_no_repeat_for_opaque_token(cli, monkeypatch):
    now = 1000
    logins = []
    monkeypatch.setattr(cli.time, "time", lambda: now)

    def login():
        session = requests.Session()
        session.headers.update(bearer(now + 300))
        logins.append(session)
        return session

    cli.login = login
    session = cli.LazySession()
    assert session.session() is logins[0]
    now = 1278
    assert session.session() is logins[0]
    now = 1279
    assert session.session() is logins[1]
    assert session.expires == 1579
    assert session.session() is logins[1]
    assert len(logins) == 2
    for token in ("opaque", "x.!.z", "x.W10.z"):
        opaque = requests.Session()
        opaque.headers["Authorization"] = f"Bearer {token}"
        assert cli.bearer_expiry(opaque) is None


@pytest.mark.parametrize("status,headers", [(403, {}), (429, {"Retry-After": "30"}),
                                           (200, {"cf-mitigated": "challenge"})])
def test_cooldown_next_step_and_doctor(cli, capsys, monkeypatch, status, headers):
    cli.reply = lambda *_: Resp(status, headers=headers)
    code, result = run(cli, capsys, monkeypatch, "--json", "me")
    assert (code, result["outcome"]) == (5, "halted")
    error = result["error"]
    assert error["http"] == status and not error["retryable"] and not error["write_happened"]
    assert "wait until" in error["next_step"] and "wallapop --json doctor" in error["next_step"]
    code, doctor = run(cli, capsys, monkeypatch, "--json", "doctor")
    assert code == 0 and doctor["data"]["halt"]["active"] and doctor["data"]["halt"]["until"]
    assert len(cli.calls) == 1
    resume_at = cli.halt_until() + 1
    monkeypatch.setattr(cli.time, "time", lambda: resume_at)
    cli.reply = lambda *_: Resp(200, {"id": "example-user"})
    code, doctor = run(cli, capsys, monkeypatch, "--json", "doctor")
    assert code == 0 and not doctor["data"]["halt"]["active"]
    code, result = run(cli, capsys, monkeypatch, "--json", "me")
    assert code == 0 and result["data"]["id"] == "example-user" and len(cli.calls) == 2


def test_auth_and_network_next_step(cli, capsys, monkeypatch):
    cli.reply = lambda *_: Resp(401)
    code, result = run(cli, capsys, monkeypatch, "--json", "me")
    assert (code, result["outcome"]) == (3, "auth")
    assert "open es.wallapop.com once in the user's Chrome" in result["error"]["next_step"]
    assert not result["error"]["retryable"] and not result["error"]["write_happened"]
    assert len(cli.calls) == 1

    def offline(*_):
        raise requests.ConnectionError("private request details")

    cli.reply = offline
    code, result = run(cli, capsys, monkeypatch, "--json", "me")
    assert (code, result["outcome"]) == (4, "upstream_error")
    assert "retry once later if it was a read" in result["error"]["next_step"]
    assert result["error"]["retryable"] and "private request details" not in json.dumps(result)


@pytest.mark.parametrize("flags", [[], ["--soft-drift"], ["--strict-drift"]])
def test_required_drift_through_the_cli(cli, capsys, monkeypatch, flags):
    cli.reply = lambda *_: Resp(200, {"currency": "EUR"})
    code, result = run(cli, capsys, monkeypatch, "--json", "wallet", *flags)
    assert (code, result["outcome"]) == (4, "drift")
    assert "wallet: GET response at $.amount: required field is missing" in result["error"]["message"]
    assert "scrubbed capture" in result["error"]["next_step"]
    assert not result["error"]["retryable"] and not result["error"]["write_happened"]


@pytest.mark.parametrize("optional,warns", [({}, False), ({"blocked": None}, False), ({"blocked": ""}, True),
                                            ({"blocked": []}, True), ({"blocked": {}}, True), ({"blocked": "invalid"}, True)])
def test_optional_drift_warns_only_on_a_wrong_type(cli, capsys, monkeypatch, optional, warns):
    body = {"amount": 5, "currency": "EUR", "new_provider_field": 42, **optional}
    cli.reply = lambda *_: Resp(200, body)
    code, result = run(cli, capsys, monkeypatch, "--json", "wallet")
    assert code == 0 and result["data"] == body
    assert any("wallet: GET response at $.blocked:" in w for w in result.get("warnings", [])) is warns
    assert not any("$.new_provider_field" in w for w in result.get("warnings", []))


def test_strict_drift_is_opt_in_and_can_be_overridden(cli, capsys, monkeypatch):
    cli.reply = lambda *_: Resp(200, {"amount": 5, "currency": "EUR", "blocked": None})
    code, result = run(cli, capsys, monkeypatch, "--json", "--strict-drift", "wallet")
    assert (code, result["outcome"]) == (4, "drift") and "$.blocked" in result["error"]["message"]
    code, result = run(cli, capsys, monkeypatch, "--json", "--strict-drift", "wallet", "--soft-drift")
    assert code == 0 and "warnings" not in result


def test_optional_wrong_types_do_not_break_task_decoders(cli, capsys, monkeypatch):
    from test_cli import fixture_body

    search = fixture_body(cli, "search.json")
    search["meta"] = ["unexpected"]
    search["data"]["section"]["items"][0]["reserved"] = "unexpected"
    inbox = fixture_body(cli, "chats.json")
    inbox["conversations"][0]["messages"] = "unexpected"
    cli.reply = lambda _, url: Resp(200, search if "/search/section" in url else inbox)
    code, env = run(cli, capsys, monkeypatch, "--json", "search", "example")
    assert code == 0 and env["data"] and env["next_cursor"] is None
    assert any("$.meta" in warning for warning in env["warnings"])
    code, env = run(cli, capsys, monkeypatch, "--json", "chats")
    assert code == 0 and env["data"][0]["last_at"] == ""
    assert any("$.conversations[0].messages" in warning for warning in env["warnings"])


def fixture_examples(cli):
    for method, routes in cli.recorded_reads().items():
        for _, example in routes:
            path = example["request"]["path"].replace("{}", "example-id")
            schema = cli.response_schema(method, path)
            yield method, path, schema, cli.restore_masked(example["body"], schema)


def test_replay_all_successful_read_schemas(cli):
    examples = list(fixture_examples(cli))
    assert len(examples) >= 24
    for method, path, schema, value in examples:
        assert schema is not None, (method, path)
        assert not [error for error in cli.schema_errors(schema, value) if not error[2]], (method, path)


def required_members(schema, value, path=(), label="$"):
    if isinstance(value, dict):
        for key in schema.get("required", []):
            component = path + (key,)
            field = f"{label}.{key}"
            yield component, field
            yield from required_members(schema["properties"][key], value[key], component, field)
    elif isinstance(value, list):
        for index, item in enumerate(value[:2]):
            yield from required_members(schema.get("items", {}), item, path + (index,), f"{label}[{index}]")


def test_removal_and_wrong_type_of_each_required_field(cli):
    mutations, responses = 0, 0
    for _, _, schema, value in fixture_examples(cli):
        fields = list(required_members(schema, value))
        if fields:
            responses += 1
        for path, label in fields:
            bad = deepcopy(value)
            parent = bad
            for key in path[:-1]:
                parent = parent[key]
            parent[path[-1]] = None
            assert any(field == label and not optional for field, _, optional in cli.schema_errors(schema, bad))
            del parent[path[-1]]
            assert (label, "required field is missing", False) in cli.schema_errors(schema, bad)
            mutations += 2
    assert responses >= 10 and mutations >= 50


def test_selftest_offline_replays_reads(cli, capsys, monkeypatch):
    code, result = run(cli, capsys, monkeypatch, "--json", "selftest")
    rows = {row["command"]: row["status"] for row in result["data"]}
    assert code == 0 and len(rows) == 23
    assert rows["item"] == rows["chat"] == rows["listing show"] == "ok"
    assert rows["delivery"] in ("ok", "n.a.")
    assert not cli.calls


def test_selftest_drift_row_names_command_and_field(cli, capsys, monkeypatch):
    request = cli.FixtureSession.request

    def wallet_drift(self, method, url, **kwargs):
        if url.rstrip("/").endswith("/payments/wallets/main"):
            return Resp(200, {"currency": "EUR"})
        return request(self, method, url, **kwargs)

    monkeypatch.setattr(cli.FixtureSession, "request", wallet_drift)
    code, result = run(cli, capsys, monkeypatch, "--json", "selftest")
    row = next(row for row in result["data"] if row["command"] == "wallet")
    assert code == 1 and row["status"] == "fail"
    assert "wallet" in row["reason"] and "$.amount" in row["reason"]


@pytest.mark.parametrize("prefix,suffix,expected", [
    ([], [], "preview"),
    (["--confirm"], [], "ok"),
    ([], ["--confirm"], "ok"),
    (["--confirm"], ["--dry-run"], "preview"),
])
def test_write_gate_full_flags(cli, capsys, monkeypatch, prefix, suffix, expected):
    code, result = run(cli, capsys, monkeypatch, "--json", *prefix, "delete", "example", *suffix)
    assert (code, result["outcome"]) == (0, expected)
    if expected == "preview":
        assert cli.calls == [] and result["data"]["requests"][0]["method"] == "DELETE"
    else:
        assert cli.calls == [("DELETE", cli.API + "/api/v3/items/example")]


def test_schema_number_does_not_accept_boolean(cli, capsys, monkeypatch):
    cli.reply = lambda *_: Resp(200, {"amount": True, "currency": "EUR"})
    code, result = run(cli, capsys, monkeypatch, "--json", "wallet")
    assert (code, result["outcome"]) == (4, "drift")
    assert "$.amount: expected number, got boolean" in result["error"]["message"]


def test_search_and_category_rows_match_provider_fields(cli, capsys, monkeypatch):
    from test_cli import fixture_body

    search = fixture_body(cli, "search.json")
    search["data"]["section"]["title"] = None  # exact-title results can carry no heading
    search["data"]["section"]["items"][0].update(id="example-item", title="Scrubbed listing title")
    categories = fixture_body(cli, "categories.json")
    category, child = categories["categories"][:2]
    categories["categories"] = [{**category, "subcategories": [child]}]
    cli.reply = lambda _, url: Resp(200, search if "/search/section" in url else categories)
    code, result = run(cli, capsys, monkeypatch, "--json", "search", "example", "-n", "1")
    assert code == 0
    item = search["data"]["section"]["items"][0]
    expected = {"id": item["id"], "title": item["title"], "price": item["price"]["amount"],
                "currency": item["price"]["currency"], "seller_id": item["user_id"]}
    assert {key: result["data"][0][key] for key in expected} == expected
    code, result = run(cli, capsys, monkeypatch, "--json", "categories")
    assert code == 0
    assert {"id": category["id"], "name": category["name"], "depth": 0} in result["data"]
    assert {"id": child["id"], "name": child["name"], "depth": 1} in result["data"]


@pytest.mark.parametrize("envelope", [False, True])
def test_paginated_listing_preserves_bare_and_wrapped_rows(cli, capsys, monkeypatch, envelope):
    rows = [{"id": "alpha"}, {"id": "beta"}]
    body = {"data": rows} if envelope else rows
    cli.reply = lambda *_: Resp(200, body, {"x-nextpage": "since=opaque-next"})
    code, result = run(cli, capsys, monkeypatch, "--json", "listings", "-n", "1")
    assert code == 0 and result["data"] == rows and result["next_cursor"] == "opaque-next"


def test_every_list_says_whether_it_was_cut(cli, capsys, monkeypatch):
    from test_cli import fixture_body
    cut = lambda env: (env["truncated"], env["next_cursor"])
    cli.reply = lambda *_: Resp(200, {"data": [{"id": "a"}]}, {"x-nextpage": "since=c1"})
    assert cut(run(cli, capsys, monkeypatch, "--json", "listings", "-n", "1")[1]) == (True, "c1")
    cli.reply = lambda *_: Resp(200, {"data": [{"id": "a"}]})
    for name in ("listings", "favorites", "favorite-lists"):
        assert cut(run(cli, capsys, monkeypatch, "--json", name)[1]) == (False, None), name
    cli.reply = lambda *_: Resp(200, [{"id": "a"}], {"x-nextpage": "page=2"})  # a raw read that cannot follow the next page still says so
    assert cut(run(cli, capsys, monkeypatch, "--json", "api", "calls")[1]) == (True, None)
    reviews = fixture_body(cli, "reviews.json")
    cli.reply = lambda *_: Resp(200, reviews)
    assert cut(run(cli, capsys, monkeypatch, "--json", "reviews", "--user", "u1", "--cursor", "2")[1]) == (True, 3) and len(cli.calls) > 0
    cli.reply = lambda *_: Resp(200, [])
    assert cut(run(cli, capsys, monkeypatch, "--json", "reviews", "--user", "u1", "--cursor", "3")[1]) == (False, None)
    chats = {**fixture_body(cli, "chats.json"), "next_from": "n2"}
    cli.reply = lambda _, url: Resp(200, {"unread_counter": 0} if url.endswith("/unread") else chats)
    env = run(cli, capsys, monkeypatch, "--json", "inbox")[1]
    assert cut(env["data"]) == (True, "n2") and env["next_cursor"] == "n2"
    chat = fixture_body(cli, "chat.json")
    for more in ("older", None):
        chat["messages"]["next_from"] = more
        cli.reply = lambda *_: Resp(200, chat)
        assert cut(run(cli, capsys, monkeypatch, "--json", "chat", "c1")[1]["data"]) == (bool(more), None)


def test_a_cut_list_says_so_in_text_too(cli, capsys, monkeypatch):
    """One line on stderr with the way to the rest; a whole list says nothing, and stdout and --json carry no trace of it."""
    from test_cli import fixture_body

    def text(*argv):
        monkeypatch.setattr(sys, "argv", ["wallapop", *argv])
        assert cli.main() == 0
        shown = capsys.readouterr()
        assert "this list is cut" not in shown.out
        return shown.err

    page = "this list is cut: add --cursor {} for the next page\n".format
    for argv in (("search", "x", "-n", "1"), ("user-items", "u", "-n", "1"), ("listings", "-n", "1"), ("listing", "list", "-n", "1"), ("favorites", "-n", "1")):
        walk(cli)
        assert text(*argv) == page("p1" if argv[0] == "search" else "c1"), argv
        assert text("--json", *argv) == "", argv
    chats, chat = fixture_body(cli, "chats.json"), fixture_body(cli, "chat.json")
    reviews, items = fixture_body(cli, "reviews.json"), {"data": [{"id": "a"}, {"id": "b"}]}
    cli.reply = lambda _, url: Resp(200, {"unread_counter": 0} if url.endswith("/unread") else chat if "/conversation/" in url else chats if "/inbox" in url
                                    else reviews if "/bff/sales/reviews/" in url else items if "/items" in url else {})
    chats["next_from"], chat["messages"]["next_from"] = "n 2", "older"
    assert text("inbox") == text("chats") == page("'n 2'")
    assert text("reviews", "--user", "u1", "--cursor", "2") == page("3")
    assert text("chat", "c1") == "this list is cut: a larger -n shows more\n"
    monkeypatch.setattr(cli, "response_schema", lambda *_: None)
    assert text("seller", "u1", "-n", "1") == "this list is cut: a larger -n shows more\n"
    chats["next_from"] = chat["messages"]["next_from"] = None
    for argv in (("inbox",), ("chats",), ("chat", "c1"), ("seller", "u1", "-n", "2"), ("favorites",)): assert text(*argv) == "", argv
    cli.reply = lambda *_: Resp(200, [{"id": "a"}], {"x-nextpage": "page=2"})
    assert text("api", "calls") == "this list is cut: the site's next page is page=2 (--param, where the command takes it)\n"


def test_delivery_and_chat_preserve_discovered_ids(cli, capsys, monkeypatch):
    from test_cli import fixture_body

    chat = fixture_body(cli, "chat.json")
    chat["item"].update(id="linked-item")
    chat["with_user"].update(hash="other-user")
    for i, message in enumerate(chat["messages"]["messages"]):
        message.update(id=f"message-{i}", timestamp=2000 - i)
    shipments = {"ongoing_deliveries": [{"request_id": "tracking-id", "status": "IN_TRANSIT",
                 "handover_mode": "pickup", "bundle": {"title": "Example bundle"}}]}
    cli.reply = lambda _, url: Resp(200, chat if "/conversation/" in url else shipments)
    code, result = run(cli, capsys, monkeypatch, "--json", "chat", "example")
    assert code == 0 and result["data"]["item_id"] == "linked-item"
    assert result["data"]["with_id"] == "other-user"
    assert result["data"]["messages"][0]["id"] == f"message-{len(chat['messages']['messages']) - 1}"
    code, result = run(cli, capsys, monkeypatch, "--json", "deliveries")
    assert code == 0 and result["data"][0]["request_id"] == "tracking-id"
    assert result["data"][0]["status"] == "IN_TRANSIT" and result["data"][0]["item"] == "Example bundle"


def test_search_goes_past_empty_pages(cli, capsys, monkeypatch):
    """`newest` pages by dates: the first pages can be empty and the matches come later."""
    from test_cli import fixture_body

    full, empty = fixture_body(cli, "search.json"), fixture_body(cli, "search.json")
    empty["data"]["section"].update(items=[], title=None)
    def pages(hit):
        def reply(*_):
            n = len(cli.calls)
            return Resp(200, {**(full if n == hit else empty), "meta": {"next_page": f"page-{n}"}})
        return reply
    cli.reply = pages(8)
    code, result = run(cli, capsys, monkeypatch, "--json", "search", "exact title", "-n", "1")
    assert code == 0 and result["data"] and len(cli.calls) == 8 and result["next_cursor"] == "page-8"
    cli.calls.clear(); cli.reply = pages(0)
    code, result = run(cli, capsys, monkeypatch, "--json", "search", "exact title", "-n", "1")
    assert code == 0 and result["data"] == [] and len(cli.calls) == 20 and result["next_cursor"] == "page-20"


def test_empty_listing_page_stops_and_preserves_cursor(cli, capsys, monkeypatch):
    cli.reply = lambda *_: Resp(200, {"data": []}, {"x-nextpage": "since=opaque-next"})
    code, result = run(cli, capsys, monkeypatch, "--json", "listings", "-n", "1")
    assert code == 0 and result["data"] == [] and result["next_cursor"] == "opaque-next"
    assert len(cli.calls) == 1


def walk(cli, rows_per_page=1):
    """A server that always has one more page: counts what the command sends."""
    n = [0]

    def reply(_, url):
        n[0] += 1
        if "/search/section" in url:
            return Resp(200, {"data": {"section": {"title": None, "items": [{"id": f"i{n[0]}", "title": "t", "price": {"amount": 1, "currency": "EUR"}, "user_id": "u", "web_slug": "s"}]}}, "meta": {"next_page": f"p{n[0]}"}})
        return Resp(200, {"data": [{"id": f"i{n[0]}"}]}, {"x-nextpage": f"since=c{n[0]}"})

    cli.reply = reply


@pytest.mark.parametrize("argv", [("search", "x"), ("listings",), ("user-items", "u"), ("favorites",)])
def test_walkers_stop_at_20_requests_and_200_with_all(cli, capsys, monkeypatch, argv):
    walk(cli)
    code, result = run(cli, capsys, monkeypatch, "--json", *argv, "-n", "500")
    assert code == 0 and len(cli.calls) == 20 and len(result["data"]) == 20
    assert result["next_cursor"] == ("p20" if argv[0] == "search" else "c20")
    cli.calls.clear()
    walk(cli)
    code, result = run(cli, capsys, monkeypatch, "--json", *argv, "--all")
    assert code == 0 and len(cli.calls) == 200 and result["next_cursor"]


def test_chats_and_inbox_all_walk_to_the_end_and_one_page_without_it(cli, capsys, monkeypatch):
    from test_cli import fixture_body

    chats, sent, last = fixture_body(cli, "chats.json"), [], 3
    row = chats["conversations"][0]

    def request(self, method, url, **kw):
        if url.endswith("/unread"): return Resp(200, {"unread_counter": 0})
        sent.append((kw.get("params") or {}).get("from"))
        n = len(sent)
        return Resp(200, {**chats, "conversations": [{**row, "hash": f"h{n}"}], "next_from": f"n{n}" if n < last else None})
    monkeypatch.setattr(requests.Session, "request", request)
    for name in ("chats", "inbox"):
        rows = lambda env, name=name: [r["id"] for r in (env["data"]["chats"] if name == "inbox" else env["data"])]
        sent.clear()
        code, one = run(cli, capsys, monkeypatch, "--json", name, "-n", "30")
        assert (code, rows(one), one["next_cursor"], sent) == (0, ["h1"], "n1", [None])  # -n stays the page size: scripts read this layout
        sent.clear()
        code, env = run(cli, capsys, monkeypatch, "--json", name, "--all")
        assert (code, rows(env), env["next_cursor"], sent) == (0, ["h1", "h2", "h3"], None, [None, "n1", "n2"])
    last = 999
    for name, pages in (("chats", 200), ("inbox", 199)):  # inbox keeps one request for the unread counter
        sent.clear()
        assert run(cli, capsys, monkeypatch, "--json", name, "--all")[1]["next_cursor"] == f"n{pages}" and len(sent) == pages


def test_walker_dry_run_sends_nothing_and_estimates(cli, capsys, monkeypatch):
    code, result = run(cli, capsys, monkeypatch, "--json", "listings", "-n", "500", "--dry-run")
    assert code == 0 and result["data"]["estimated_requests"] == 20 and cli.calls == []
    code, result = run(cli, capsys, monkeypatch, "--json", "listings", "--all", "--dry-run")
    assert result["data"]["estimated_requests"] == 200 and cli.calls == []
    for argv, sent in ((("pending-reviews",), 20), (("pending-reviews", "--all"), 200), (("chats",), 1), (("inbox",), 2), (("inbox", "--all"), 200), (("seller", "u1"), 12), (("seller", "u1", "-n", "500"), 22)):
        code, result = run(cli, capsys, monkeypatch, "--json", *argv, "--dry-run")
        assert (code, result["data"]["estimated_requests"], cli.calls) == (0, sent, []), argv
    walk(cli)
    page = cli.reply
    cli.reply = lambda method, url: page(method, url) if url.endswith("/items") else Resp(200, {"id": "u1"})
    assert run(cli, capsys, monkeypatch, "--json", "seller", "u1", "-n", "500")[0] == 0 and len(cli.calls) == 22  # the estimate is what the longest run sends
