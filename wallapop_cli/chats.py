"""Conversations, offers, Wallapop's support chat and the PubNub writes."""
import json
import re
import shlex
import urllib.parse
import uuid

import requests

from .base import MAX_CHARS, PUBNUB, STAGES, CliError, check_support, done, fields, max_requests, out, run, when
from .session import LazySession, blocked, call, get, pace, preview

# --- chats ----------------------------------------------------------------------------------------

def chat_pages(s, args, others=0):
    """One inbox page of --limit chats, or with --all every page up to the run's request ceiling, less the `others` the command sends. Returns (conversations, next_cursor)."""
    found, cursor, seen = [], args.cursor, set()
    while True:
        if cursor in seen: raise CliError("pagination cursor repeated", 4)
        seen.add(cursor)
        d = get(s, "/bff/messaging/inbox", page_size=args.limit, max_messages=1, **({"from": cursor} if cursor else {}))
        found += d["conversations"]
        cursor = d.get("next_from")
        if not (run.all and cursor and d["conversations"]) or len(seen) >= max_requests() - others: return found, cursor


def chat_rows(conversations, role=False):
    rows = []
    for c in conversations:
        messages = fields(c.get("messages")).get("messages")
        m = fields(messages[0]) if isinstance(messages, list) and messages else {}
        try:
            last_at = when(m["timestamp"]) if m.get("timestamp") is not None else ""
        except (TypeError, ValueError, OverflowError, OSError):
            last_at = ""
        rows.append({"id": c["hash"], "with": c["with_user"]["name"], "with_id": c["with_user"].get("hash"), "item": c["item"]["title"], "unread": c["unread_messages"],
                     "last_at": last_at, "last_from": "me" if m.get("from_self") else c["with_user"]["name"] if m.get("type", "text") == "text" else "system", "last_type": m.get("type"), "last": m.get("text") or ""})
        if role: rows[-1]["role"] = "seller" if c["item"].get("is_mine") else "buyer"  # seller: the chat is about one of my listings
    return rows


def inbox(s, args):
    """Task: the inbox plus the account's unread counter; --unread keeps only chats with unread messages."""
    found, cursor = chat_pages(s, args, others=1)
    rows = [r for r in chat_rows(found, role=True) if r["unread"] or not args.unread]
    n = get(s, "/api/v3/instant-messaging/messages/unread")["unread_counter"]
    out({"unread": n, "chats": rows, "truncated": bool(cursor), "next_cursor": cursor or None}, [f"{'*' if r['unread'] else ' '} {r['id']}  {r['last_at']}  {r['role']:<6} {r['with'][:18]:<18} | {r['item'][:40]:<40} | {r['last_from']}: {str(r['last'])[:60]!r}" for r in rows]
        + [f"{n} unread messages, {len(rows)} chats shown"], next_cursor=cursor)


def chats(s, args):
    found, cursor = chat_pages(s, args)
    rows = chat_rows(found)
    out(rows, [f"{'*' if r['unread'] else ' '} {r['id']}  {r['last_at']}  {r['with'][:18]:<18} | {r['item'][:40]:<40} | {r['last_from']}: {str(r['last'])[:60]!r}" for r in rows]
        + [f"{len(rows)} chats, {sum(1 for r in rows if r['unread'])} unread (* = unread)"], next_cursor=cursor)


def chat(s, args):
    c = get(s, f"/bff/messaging/conversation/{args.id}", max_messages=args.limit)
    msgs = sorted((c["messages"]["messages"] or []), key=lambda m: int(m["timestamp"]))
    name = c["with_user"]["name"]
    rows = [{"id": m.get("id"), "at": when(m["timestamp"]), "from": "me" if m.get("from_self") else (name if m["type"] == "text" else "system"), "type": m["type"], "text": m.get("text") or "", "status": m.get("status"),
             **({"extra": {k: v for k, v in m.items() if k not in ("id", "timestamp", "from_self", "type", "text", "status", "time_token")}} if m["type"] != "text" else {})} for m in msgs]
    out({"with": name, "with_id": c["with_user"].get("hash"), "item": c["item"]["title"], "item_id": c["item"].get("id") or c["item"].get("hash"), "channel": c.get("channel"), "messages": rows,
         "truncated": bool(c["messages"].get("next_from")), "next_cursor": None},
        [f"{name} | {c['item']['title']} | {c['item'].get('status', '')}"] + [f"{r['at']}  {r['from']}: {r['text']}" + ("" if r["type"] == "text" else f"  [{r['type']}]") for r in rows])


# --- offers ---------------------------------------------------------------------------------------

OFFER_LINK = re.compile(r"/chat/offer/([0-9a-fA-F-]{36})")


def offer_ref(s, conversation):
    """The offer behind a chat. The seller's web chat opens it from the newest offer message's «Ver» button (/chat/offer/ID); the buyer's
    from delivery chat details (conversation topic_id -> offer_call_to_action.offer_id), which answer NO_ACTION to the seller."""
    c = get(s, f"/bff/messaging/conversation/{urllib.parse.quote(conversation, safe='')}", max_messages=50)
    for m in sorted(fields(c.get("messages")).get("messages") or [], key=lambda m: -int(m.get("timestamp") or 0)):
        if m.get("type") != "text" and (hit := OFFER_LINK.search(str(m.get("payload") or ""))): return c, None, hit.group(1)
    topic = c.get("topic_id")
    if not topic: return c, None, None
    d = get(s, "/api/v3/delivery/chat/details", topic_id=topic)
    return c, d, fields(fields(d.get("call_to_action")).get("offer_call_to_action")).get("offer_id")


def offer_actions(o):
    rows = []
    for a in fields(o.get("offer_status")).get("actions") or []:
        act = fields(a.get("action")); pay = fields(act.get("payload"))
        rows.append({"title": a.get("title"), "state": a.get("state"), "action_type": act.get("action_type"), "name": pay.get("name") or pay.get("destination")})
    return rows


def money(v):
    return fields(v).get("value") or fields(v).get("amount")


def offer(s, args):
    """Task: the newest offer in one chat (or --offer-id): price, status and the actions the site offers. --accept, --decline or --counter EUR
    answer the one in --offer-id as the web's offer screen does (PATCH offers/ID/status ACCEPTED|DECLINED, PATCH offers/ID/offer-price); writes preview unless --confirm."""
    writes = [w for w in (args.accept, args.decline, args.counter is not None) if w]
    if len(writes) > 1: raise CliError("use only one of --accept, --decline, --counter", 2)
    if not args.id and not args.offer_id: raise CliError("give a CONVERSATION_ID or --offer-id", 2)
    if writes:
        oid = args.offer_id
        if not oid:  # never the newest one at execution: another offer may have arrived since the user read this one
            flag = "--accept" if args.accept else "--decline" if args.decline else "--counter"
            raise CliError(f"{flag} needs --offer-id, the offer you read", 2, hint=f"run `wallapop offer {shlex.quote(args.id)}`: it prints the offer_id and the price to answer")
        path = f"/api/v3/delivery/offers/{urllib.parse.quote(oid, safe='')}"
        if args.counter is not None:
            call(s, "PATCH", path + "/offer-price", json={"offer_price_amount": args.counter, "offer_price_currency": "EUR"})
            what = f"counter-offer {args.counter:g} EUR"
        else:
            call(s, "PATCH", path + "/status", json={"status": "ACCEPTED" if args.accept else "DECLINED"})
            what = "accepted" if args.accept else "declined"
        return done(f"offer {oid}: {what}", offer_id=oid)
    c, d, oid = (None, None, args.offer_id) if args.offer_id else offer_ref(s, args.id)
    if not oid:
        return out({"offer_id": None, "conversation": args.id, "topic_id": fields(c).get("topic_id"), "call_to_action": fields(d).get("call_to_action")},
                   ["no offer in this chat"])
    o = get(s, "/bff/delivery/offer-details", offer_id=oid)
    info, st, an = fields(o.get("offer_info")), fields(o.get("offer_status")), fields(o.get("offer_analytics"))
    row = {"offer_id": oid, "conversation": args.id or None, "state": an.get("offer_status"), "status": st.get("status"), "title": st.get("title"),
           "description": st.get("description"), "price": money(info.get("price")), "amount": fields(an.get("offer_price")).get("amount"),
           "items_price": money(info.get("items_price")), "role": an.get("user_type"), "buyer_id": an.get("buyer_user_id"),
           "items": [{"id": i.get("id"), "title": i.get("title"), "price": money(i.get("price"))} for i in info.get("items") or [] if isinstance(i, dict)],
           "actions": offer_actions(o), **({"raw": o} if args.raw else {})}
    out(row, [f"offer {oid}: {row['price']} for {row['items_price']} | {row['state'] or row['status']} | {row['title'] or ''}", str(row["description"] or "")]
        + [f"  {a['title']}: {a['name']} ({a['state']})" for a in row["actions"]])

def unread(s, args):
    d = get(s, "/api/v3/instant-messaging/messages/unread"); out(d, [f"{d['unread_counter']} unread"])


def pubnub(s, method, url, params, **kw):
    """One PubNub write with the messaging token (fetched only when executing). No redirects, never retried; a sent request that fails is unconfirmed."""
    params["auth"] = get(s, "/api/v3/instant-messaging/token")["token"]
    what = f"{method} {url.split('/')[3]}"
    with pace():
        STAGES.append(stage := {"request": what, "landed": None})
        try: r = requests.request(method, url, params=params, timeout=30, allow_redirects=False, **kw)
        except requests.RequestException as e: raise CliError(f"{what}: network error ({type(e).__name__}); the message may have landed", 4) from None
        if 400 <= r.status_code < 500 and r.status_code not in (403, 408, 429) and r.headers.get("cf-mitigated") != "challenge": stage["landed"] = False
        if r.status_code == 403 and r.headers.get("cf-mitigated") != "challenge":  # the web app counts a 403 publish as sent (isPubNubNotAllowedError); 04/12/2026 one landed
            raise CliError(f"{what}: HTTP 403, which Wallapop's web app counts as sent; the message may have landed", 4, 403)
        blocked(r, what)  # a 429 or challenge on a sent write stays unknown too
    if r.status_code != 200:
        raise CliError(f"{what} failed: HTTP {r.status_code}", 3 if r.status_code == 401 else 4, r.status_code)
    data = r.json()  # a page is no acknowledgement: the write stays unknown
    stage["landed"] = True
    return data


def reply_args(s, args):
    """`reply CONVERSATION TEXT` (task form: channel and both user hashes come from a chat read and `me`) or the legacy `reply CONVERSATION CHANNEL FROM_USER TO_USER TEXT`."""
    if len(args.rest) == 4: args.channel, args.from_user, args.to_user, args.text = args.rest
    elif len(args.rest) == 1:
        args.text = args.rest[0]
        if not args.text.strip() or len(args.text) > MAX_CHARS: raise CliError(f"text must contain 1–{MAX_CHARS} characters", 2)
        if run.confirm:
            c = get(s, f"/bff/messaging/conversation/{urllib.parse.quote(args.conversation, safe='')}", max_messages=1)
            args.channel, args.to_user, args.from_user = c["channel"], c["with_user"]["hash"], get(s, "/api/v3/users/me")["id"]
        else:
            args.channel, args.to_user, args.from_user = "{channel}", "{recipient}", "{sender}"
    else: raise CliError("reply takes CONVERSATION_ID \"TEXT\" (quote the message) or CONVERSATION CHANNEL FROM_USER TO_USER TEXT", 2)


def support(s, args):
    """Wallapop's support assistant, as the web chat does: GET the chatbot (opens the chat, returns its id), then POST the query."""
    query = args.query.strip()
    check_support({"query": query})
    chat = args.chat
    if not chat:
        rows = call(s, "GET", "/api/v3/ai-pg/chatbot", params={"platform": "WEB"})
        chat = (rows[0].get("chat_id") if isinstance(rows, list) and rows and isinstance(rows[0], dict) else None) or "{chat_id}"
        if chat == "{chat_id}" and run.confirm: raise CliError("the support chat did not return a chat id", 4, hint="nothing was sent; retry later")
    body = call(s, "POST", f"/api/v3/ai-pg/chatbot/{urllib.parse.quote(chat, safe='{}')}/message/query", json={"query": query})
    if body is None:
        return done("", deferred="The chat id comes from the chat opened at execution (--chat ID continues an open chat and skips that request).")
    rows = [r for r in (body if isinstance(body, list) else [body]) if isinstance(r, dict)]
    out(body, [f"{r.get('author', '')}: {r['text']}" for r in rows if r.get("text")] or None, chat_id=chat)


def pn_publish(s, args):
    reply_args(s, args)
    if not args.text.strip() or len(args.text) > MAX_CHARS:
        raise CliError(f"text must contain 1–{MAX_CHARS} characters", 2)
    meta = {"type": "text", "sender": {"platform": {"app_version": "[live version.json, no dots]", "os_version": "0"}},
            "to_user_hash": args.to_user, "from_user_hash": args.from_user, "conversation_hash": args.conversation}
    msg = {"id": str(uuid.uuid4()), "payload": {"text": args.text}}
    message = urllib.parse.quote(json.dumps(msg, ensure_ascii=False, separators=(",", ":")), safe="")
    channel = urllib.parse.quote(args.channel, safe="")
    url = f"https://ps.pndsn.com/publish/{PUBNUB['pub']}/{PUBNUB['sub']}/0/{channel}/0/{message}"
    params = {"meta": json.dumps(meta, separators=(",", ":")), "auth": "[REDACTED]", "uuid": args.from_user, "pnsdk": "PubNub-JS-Web/13.0.3"}
    if not run.confirm:
        preview("GET", url, params=params)
        if len(args.rest) == 1:
            return done("", deferred="The channel and participants are resolved from the conversation and the current profile at execution.")
        return done("")
    s = s.session() if isinstance(s, LazySession) else s
    meta["sender"]["platform"]["app_version"] = s.headers.get("X-AppVersion", "")
    params["meta"] = json.dumps(meta, separators=(",", ":"))
    response = pubnub(s, "GET", url, params)
    if not isinstance(response, list) or response[:1] != [1]:
        STAGES[-1]["landed"] = None
        raise CliError("PubNub did not acknowledge the message", 4)
    out(response)


def mark_read(s, args):
    channel = urllib.parse.quote(args.channel, safe="")
    time_token = urllib.parse.quote(args.time_token, safe="")
    url = f"https://ps.pndsn.com/v1/message-actions/{PUBNUB['sub']}/channel/{channel}/message/{time_token}"
    params, body = {"auth": "[REDACTED]", "uuid": args.user}, {"type": "seen", "value": "{}"}
    if not run.confirm:
        preview("POST", url, params=params, json=body)
        return done("")
    out(pubnub(s, "POST", url, params, json=body))


def chat_state(s, args):
    c = args.cmd
    if c == "archive": call(s, "PUT", "/api/v3/instant-messaging/conversations/archive", json={"conversation_ids": [args.id]})
    elif c == "unarchive": call(s, "PUT", "/api/v3/instant-messaging/conversations/unarchive", json={"conversation_ids": [args.id]})
    elif c == "block":
        call(s, "PUT", "/api/v3/instant-messaging/privacy/user", json={"block_user_hashes": [args.id]})
    elif c == "unblock":
        call(s, "DELETE", "/api/v3/instant-messaging/privacy/user", json={"unblock_user_hashes": [args.id]})
    done(f"{c} {args.id}: ok", id=args.id)
