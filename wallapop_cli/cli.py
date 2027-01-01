"""The command line: the parser, the task-level help and one envelope for every outcome."""
import argparse
import json
import mimetypes
import os
import re
import signal
import sys
import urllib.parse
from contextlib import ExitStack

import requests
from cli_session.cli import hint

from .base import (
    ACTIONS,
    API,
    ARGV,
    CONFIG_FILE,
    DRIFT_WARNINGS,
    EXITS,
    JWT,
    NEXT_STEP,
    PUBNUB,
    SLUG,
    STAGES,
    STATE_GET,
    VERSION,
    WEB,
    CliError,
    browser_only,
    check_support,
    done,
    emit,
    kv,
    max_requests,
    out,
    query_pairs,
    redact_text,
    run,
    write_happened,
)
from .chats import chat, chat_state, chats, inbox, mark_read, offer, pn_publish, support, unread
from .gated import GATED, gated_write
from .maintain import doctor, drift, selftest
from .market import READS, categories, delivery_for, favorite_list_write, favorite_lists, favorite_set, favorites, follow, item, reviews, saved_search_set, saved_searches, search, search_image, seller, table_read, user_items, wallet
from .selling import (
    bulk_delete,
    create_item,
    deliveries,
    delivery,
    delivery_write,
    dispute,
    edit,
    item_state,
    listing_edit,
    listing_show,
    listings,
    pending_reviews,
    photo_add,
    photo_delete,
    profile_image,
    review_create,
    seller_requests,
    ship,
    upload_draft_photo,
)
from .session import LazySession, call, preview

# --- cli ------------------------------------------------------------------------------------------

class Parser(argparse.ArgumentParser):
    """Built on first use: a run needs one of the ~400 command parsers, and building them all was the largest part of its start-up."""
    def __init__(self, *a, **k): self._todo = [(super().__init__, a, {"allow_abbrev": False, **k})]  # `--conf` must not mean --confirm: an approval hook can then match the full flag
    def later(self, f, *a, **k): f(*a, **k) if self._todo is None else self._todo.append((f, a, k))
    def add_argument(self, *a, **k): self.later(super().add_argument, *a, **k)
    def set_defaults(self, **k): self.later(super().set_defaults, **k)

    def __getattr__(self, name):  # only reached while an attribute is missing, so any use of the parser builds it
        todo, self.__dict__["_todo"] = self.__dict__.get("_todo"), None
        if not todo: raise AttributeError(name)
        for f, a, k in todo: f(*a, **k)
        return getattr(self, name)

    def error(self, message): raise CliError(f"usage: {message.split(' (choose from')[0]}", 2, hint=hint(p, ARGV, message))


p = Parser(formatter_class=argparse.RawDescriptionHelpFormatter, prog="wallapop", description=None, epilog="Exit codes: " + "; ".join(f"{k} {v}" for k, v in EXITS.items()) + ". Every write previews offline unless --confirm (abbreviated flags are rejected). Pagination: -n/--limit N where listed, --cursor TOKEN (= next_cursor of the previous page); a run sends at most 20 requests, 200 with --all (which ignores --limit); --dry-run prints the estimate.")
p.add_argument("--json", action="store_true", help='machine output: {"schema_version":2,"ok":true,"outcome":"ok|preview","exit_code":0,"data":..,"error":null}, and "truncated" and "next_cursor" with a list; errors {"ok":false,"outcome":SLUG,"exit_code":N,"data":null,"error":{code:SLUG,message,retryable,write_happened,writes,next_step,http,hint}}; accepted before or after the command')
p.add_argument("--confirm", action="store_true", help="execute writes; without it every non-GET only previews offline (method, URL, body)")
p.add_argument("--soft-drift", action="store_true", help="warn about optional response fields (default, overrides --strict-drift)")
p.add_argument("--strict-drift", action="store_true", help="fail on optional response changes as well as required changes")
p.add_argument("--fields", type=lambda v: [f for f in v.split(",") if f], metavar="A,B", help="keep only these keys of each row of a list result (for example id,title,price)")
p.add_argument("--dry-run", action="store_true", help="explicit preview (the default); wins over --confirm")
p.add_argument("--version", action="version", version=VERSION)
sub = p.add_subparsers(dest="cmd", required=True, metavar="COMMAND")


HELP = {}  # endpoint command -> one-line help, listed by `wallapop api --help`; the top-level help shows only TASK_GROUPS


def add(name, fn, help, parent=None, **defaults):
    q = (parent or sub).add_parser(name, description=help, **({"help": help} if parent not in (None, sub) else {}))  # top level: no help=, so argparse lists nothing and the grouped task list is printed instead
    q.set_defaults(fn=fn, **defaults)
    if parent is None: HELP[name] = help
    for flag, h in (("--json", "machine output (also before the command)"), ("--confirm", "execute a write (also before the command)"), ("--dry-run", "force the preview; wins over --confirm"), ("--soft-drift", "warn about optional response fields (default, overrides --strict-drift)"), ("--strict-drift", "fail on optional response changes as well as required changes")):
        q.add_argument(flag, action="store_true", default=argparse.SUPPRESS, help=h)  # the globals also work after the command
    q.add_argument("--fields", type=lambda v: [f for f in v.split(",") if f], metavar="A,B", default=argparse.SUPPRESS, help="keep only these keys of each row of a list result (for example id,title,price)")
    return q


def body_args(q, required, help):
    g = q.add_mutually_exclusive_group(required=required)
    g.add_argument("--data", help=help + "; no secrets here, they are refused (use --data-stdin)")
    g.add_argument("--data-stdin", action="store_true", help="read the JSON body from stdin: the only way to pass passwords, tokens, card or bank data")


ARGV_SECRET = re.compile(r"passw|parola|token|authori[sz]ation|cookie|secret|card|cvv|iban|api_?key", re.I)


FREE_TEXT = {name for name, (path, _, _) in READS.items() if "={id}" in path}  # their ID is a query value


def check_ids(args):
    """An empty id, `..` or one of ? # % / would turn the request into another one."""
    for name in ("id", "ids", "item", "items", "picture_id", "sale_id", "offer_id", "conversation", "user", "buyer"):
        value = getattr(args, name, None)
        for one in value if isinstance(value, list) else [value]:
            if isinstance(one, str) and re.search(r"^\.*$|[?#%/\s]", one) and args.cmd not in FREE_TEXT:
                raise CliError(f"{name}: {one!r} is not an id", 2, hint="give it as a list command prints it: not empty, no spaces, no ? # % /")


def argv_secret(args):
    """Name of the first argv option carrying a secret-looking key (JSON keys at any depth, KEY=VALUE keys) or a bearer/JWT value, else None."""
    def keys(v):
        if isinstance(v, dict): return any(ARGV_SECRET.search(str(k)) or keys(x) for k, x in v.items())
        return isinstance(v, list) and any(keys(x) for x in v)
    for opt in ("data", "header", "param", "field", "form"):
        raw = getattr(args, opt, None)
        if not raw: continue
        if opt == "data":
            try: hit = keys(json.loads(raw))
            except ValueError: hit = False
        else: hit = any(ARGV_SECRET.search(i.partition("=")[0]) for i in raw)
        if hit or JWT.search(raw if opt == "data" else " ".join(raw)): return "--" + opt
    return None


WALKERS = (search, user_items, listings, favorites, chats, inbox, pending_reviews, seller)  # commands whose request count grows with the data


def limit(v):
    n = int(v)
    if not 1 <= n <= 500: raise argparse.ArgumentTypeError("must be 1-500")
    return n


def price(v):
    if not (0 < (n := float(v)) < 1_000_000 and round(n, 2) == n): raise argparse.ArgumentTypeError("must be a positive price with at most 2 decimals, under 1000000")
    return n


def chat_id(v):
    if not re.fullmatch(r"[\w.-]+", v): raise argparse.ArgumentTypeError("must be the chat_id of an earlier support answer")
    return v


def paging(q, limit_=30):
    q.add_argument("-n", "--limit", "--amount", "--count", "--max", type=limit, default=limit_, help=f"at least N rows, whole server pages (1-500, default {limit_}); at most 20 requests per run"); q.add_argument("--cursor", help="next_cursor of the previous page")
    q.add_argument("--all", "--all-pages", action="store_true", help="every page, ignoring --limit, up to 200 requests per run; next_cursor resumes")
    return q


add("selftest", selftest, "run every read task on fixtures; --live uses the actual site and discovers IDs").add_argument("--live", action="store_true", help="use the real site (read-only)")
add("doctor", doctor, "offline check: cookie source, Chrome profile, session state, state paths, cool-down (no network, no login); --live adds one GET of the website session endpoint").add_argument("--live", action="store_true")
add("drift", drift, "offline check that every mapped command exists; --live: web version + bundle id vs the last seen, and one public read's shape vs its fixture (2 GETs, no login)").add_argument("--live", action="store_true", help="compare with the live site (2 anonymous GETs)")
add("wallet", wallet, "wallet balance")
q = paging(add("search", search, "search all of Wallapop: keywords + filters")); q.add_argument("keywords", nargs="?", default="")
q.add_argument("--order", default="newest", choices=["newest", "most_relevance", "price_low_to_high", "price_high_to_low", "closest"]); q.add_argument("--min-price", type=float); q.add_argument("--max-price", type=float)
q.add_argument("--category", type=int); q.add_argument("--condition"); q.add_argument("--distance-km", type=int); q.add_argument("--shipping", action="store_true"); q.add_argument("--param", action="append", default=[], help="extra KEY=VALUE query param (repeatable)")
add("search-image", search_image, "search by image: uploads it (write: previews unless --confirm)").add_argument("file")
add("item", item, "any listing's public detail").add_argument("id")
paging(add("user-items", user_items, "any user's listings")).add_argument("id")
q = add("delivery-for", delivery_for, "shipping transaction between a user and an item"); q.add_argument("--user", required=True); q.add_argument("--item", required=True)
q = add("reviews", reviews, "reviews received (mine, or --user ID)"); q.add_argument("--user", help="user id (default: my account)"); q.add_argument("--page", "--cursor", type=int, default=0); q.add_argument("--order", default="creation_desc")
q = add("review-create", review_create, "review the other party of a finished sale (real person: --dry-run first; ID is not the request id of delivery and dispute)"); q.add_argument("sale_id", metavar="ID", help="sale id (see pending-reviews), or the item id or chat id of that sale"); q.add_argument("--stars", type=int, choices=range(1, 6), required=True); q.add_argument("--comment", default="")
paging(add("listings", listings, "my active listings (--sold: my sold ones)"), 50).add_argument("--sold", action="store_true", help="my sold listings instead")
PHOTO_ORDER_HELP = "position sent with the photo; 0 does not make it the main photo: reorder with `wallapop api edit ITEM_ID --data JSON` (the whole item, photos in `pictures`)"
EDIT_BODY = """replace an existing listing with the complete edit payload

A full update. Read `item ID`, `item-edit ID` and `item-form-components --data JSON` (`fields`: the item id and its last taxonomy id; `mode`:
{"action": "edit", "id": NEW_UUID}). Body: `attributes` keeps each filled form value (text as it is, the option id of a dropdown, a number for
price_amount); `category_leaf_id`; `apply_discount` false; `location` the listing's latitude and longitude with `approximated` false; `delivery`
allowed_by_user and cost_configuration_id from `shipping`, max_weight_kg from type_attributes.up_to_kg.value as a number (a string gets an
empty HTTP 400); `pictures` [{"id": ..., "order": 0}, ...] in the order wanted. Preview without --confirm; afterwards read `item ID` back."""
q = add("edit", edit, EDIT_BODY); q.formatter_class = argparse.RawDescriptionHelpFormatter
q.add_argument("id")
body_args(q, True, "complete JSON item update; read item-edit and item-form-components first")
q.add_argument("--photo", help="replace the main image in the same update")
q = add("photo-add", photo_add, "append a photo to one of my listings"); q.add_argument("id"); q.add_argument("file"); q.add_argument("--order", type=int, required=True, help=PHOTO_ORDER_HELP)
q = add("photo-delete", photo_delete, "remove a photo (id from `item ID` images[].id)"); q.add_argument("id"); q.add_argument("picture_id")
BUYER_HELP = "record an in-person sale to this user (an id of `listing buyers ITEM_ID`), so both can be reviewed"
for c, h in (("reserve", "mark reserved, or clear with --clear"), ("sold", "mark sold outside Wallapop"), ("delete", "delete a listing"),
             ("deactivate", "hide a listing (Wallapop PRO required)"), ("activate", "show an on-hold listing again if eligible"), ("reactivate", "renew an expired listing")):
    q = add(c, item_state, h); q.add_argument("id")
    if c == "reserve": q.add_argument("--clear", action="store_true")
    if c == "sold": q.add_argument("--buyer", metavar="USER_ID", help=BUYER_HELP)
add("bulk-delete", bulk_delete, "delete several listings (max 40)").add_argument("ids", nargs="+")
add("categories", categories, "category tree with ids (for publish --category)")
q = add("create-item", create_item, "create a listing from its complete JSON payload and main image")
q.add_argument("file")
body_args(q, True, "complete JSON item object for the multipart request")
q = add("upload-draft-photo", upload_draft_photo, "upload an image to the listing wizard")
q.add_argument("id")
q.add_argument("file")
paging(add("favorites", favorites, "items I favourited"), 50)
add("favorite-lists", favorite_lists, "my favourite lists")
add("favorite", favorite_set, "favourite an item, or remove with --clear").add_argument("id")
add("follow", follow, "follow a user, or remove with --clear").add_argument("id")
for name in ("favorite", "follow"):
    sub.choices[name].add_argument("--clear", action="store_true")
add("saved-searches", saved_searches, "my saved searches (alerts)")
add("saved-search-add", saved_search_set, "save a search alert").add_argument("keywords")
add("saved-search-delete", saved_search_set, "delete a saved search").add_argument("id")
paging(add("chats", chats, "inbox, newest first, unread flagged"))
q = add("chat", chat, "messages of one conversation"); q.add_argument("id"); q.add_argument("-n", "--limit", "--amount", "--count", "--max", type=limit, default=100, help="newest N messages (1-500)")
q = add("offer", offer, "the newest offer in one chat: price, status, actions; --accept, --decline or --counter EUR answer the one in --offer-id (writes preview unless --confirm)"); q.add_argument("id", nargs="?"); q.add_argument("--offer-id", help="offer id instead of a chat; required to answer one"); q.add_argument("--raw", action="store_true", help="also print the whole offer-details response")
q.add_argument("--accept", action="store_true", help="accept it: the buyer then has 24 h to buy at that price"); q.add_argument("--decline", action="store_true", help="decline it"); q.add_argument("--counter", type=price, metavar="EUR", help="answer with a new price")
add("unread", unread, "unread message counter")
q = add("reply", pn_publish, "send one chat message (max 300 chars): reply CONVERSATION_ID \"TEXT\" previews offline and resolves the channel and users when executing; the older form CONVERSATION CHANNEL FROM_USER TO_USER TEXT supplies them directly")
q.add_argument("conversation"); q.add_argument("rest", nargs="+", metavar="TEXT", help="the quoted message, or CHANNEL FROM_USER TO_USER TEXT")
q = add("support", support, "ask Wallapop support's chat one question (max 255 chars) and print its reply; opens the chat unless --chat ID is given (write: previews unless --confirm)")
q.add_argument("query", help="the question, quoted"); q.add_argument("--chat", type=chat_id, metavar="CHAT_ID", help="continue this chat (chat_id of an earlier answer) instead of opening one")
q = add("read", mark_read, "preview a seen receipt for one message")
for name in ("channel", "time_token", "user"):
    q.add_argument(name)
for c, h in (("archive", "archive a conversation"), ("unarchive", "unarchive a conversation"), ("block", "block a user (USER_HASH = chats[].with_id)"), ("unblock", "unblock a user")):
    add(c, chat_state, h).add_argument("id")
add("deliveries", deliveries, "ongoing shipments as seller (--buyer: as buyer)").add_argument("--buyer", action="store_true", help="shipments I am receiving instead")
q = add("delivery", delivery, "tracking details of one shipment"); q.add_argument("id"); q.add_argument("--by", choices=["request", "transaction"], default="request")
q = add("ship", ship, "how to send a sale: the options the site offers, or --mode to choose one"); q.add_argument("id", help="REQUEST_ID from deliveries")
q.add_argument("--mode", choices=["POST_OFFICE", "HOME_PICKUP", "CLICK_AND_COLLECT"], help="choose this one: accepts the sale and creates the label"); q.add_argument("--carrier", help="when the mode has more than one")
q.add_argument("--reject", action="store_true", help="reject the sale request instead of choosing how to send it")
add("dispute", dispute, "a buyer's dispute on one of my shipments: status, claim, return").add_argument("id", help="REQUEST_ID from deliveries")
add("dispute-accept", delivery_write, "accept a buyer's dispute (agree to the return)").add_argument("id", help="dispute id from `dispute`")
q = add("dispute-escalate", delivery_write, "contest a buyer's dispute: Wallapop decides"); q.add_argument("id", help="dispute id from `dispute`"); q.add_argument("reason", help="60-1000 characters")
for c, h in (("delivery-cancel", "cancel a shipping transaction as seller"), ("delivery-quality-approve", "seller approves the quality check of a returned item"), ("delivery-quality-report", "seller reports an issue in the quality check")):
    add(c, delivery_write, h).add_argument("id")

for _n, (_p, _h, _id) in READS.items():
    _q = add(_n, table_read, _h)
    if _id: _q.add_argument("id")
    _q.add_argument("--param", action="append", default=[], metavar="KEY=VALUE", help="extra query parameter (repeatable)")
q = add("seller-requests", seller_requests, "shipping requests between a buyer and one of my items"); q.add_argument("--buyer", required=True, help="buyer user hash"); q.add_argument("--item", required=True, help="item id")
q = add("favorite-list-create", favorite_list_write, "create a favourite list"); q.add_argument("name")
q = add("favorite-list-rename", favorite_list_write, "rename a favourite list"); q.add_argument("id"); q.add_argument("name")
add("favorite-list-delete", favorite_list_write, "delete a favourite list").add_argument("id")
q = add("favorite-list-add", favorite_list_write, "add items to a favourite list"); q.add_argument("id"); q.add_argument("items", nargs="+")
q = add("favorite-list-remove", favorite_list_write, "remove one item from a favourite list"); q.add_argument("id"); q.add_argument("item")
for _n in ("profile-image", "profile-cover"):
    add(_n, profile_image, "change my PUBLIC profile " + ("picture" if _n == "profile-image" else "cover") + " (write: previews unless --confirm)").add_argument("file")
for _n, (_m, _p, _h, _b, _pos) in GATED.items():
    _q = add(_n, gated_write, f"{_h} [{_m} {_p}; write: previews unless --confirm]")
    for _a in _pos:
        if _a.endswith("*"): _q.add_argument(_a[:-1], nargs="+")
        else: _q.add_argument(_a)
    if _b is None: _q.later(body_args, _q, not _pos, "JSON body (not capturable without executing the action)")
    if _n == "bump-use": _q.add_argument("--type", default="city_bump"); _q.add_argument("--days", type=int, default=3)
    if _n == "bump-schedule": _q.add_argument("--start", type=int, required=True, help="epoch ms"); _q.add_argument("--end", type=int, required=True); _q.add_argument("--type", default="city_bump")
    if _n == "bump-buy": _q.add_argument("--charged-with", default="CREDIT_CARD")
    if _n in ("payment-intent", "payment-intent-confirm"): _q.add_argument("--order", required=True)
    if _n == "payment-intent-confirm": _q.add_argument("--method", required=True)
    if _n == "subscription-retry":
        _q.add_argument("--invoice", required=True)
        _q.add_argument("--method", required=True)
    if _n == "profile-set": _q.add_argument("--field", action="append", default=[], metavar="KEY=VALUE")
    if _n == "profile-location": _q.add_argument("--lat", type=float, required=True); _q.add_argument("--lon", type=float, required=True)
    if _n == "email-set": _q.add_argument("--email", required=True)
    if _n == "password-change": _q.add_argument("--password-stdin", action="store_true", required=True, help="read the current password, then the new one, one per line from stdin (never as arguments)")
    if _n == "account-delete": _q.add_argument("--reason", required=True); _q.add_argument("--other", default="")


def action(s, args):
    method, route, mode = ACTIONS[args.cmd]
    ids, parts = list(args.ids), route.split("/")
    holes = [i for i, x in enumerate(parts) if x == "{}"]
    if len(ids) != len(holes): raise CliError(f"{args.cmd} needs {len(holes)} id(s) for {route}", 2)
    for i, v in zip(holes, ids, strict=False): parts[i] = urllib.parse.quote(str(v), safe="")
    path, extra = "/" + "/".join(parts), query_pairs(args.param)
    try: data = json.loads(args.data) if args.data else None
    except ValueError: raise CliError("--data is not valid JSON", 2) from None
    options = {"params": extra or None, "headers": kv(args.header) or None}
    if "ai-pg/" in route: check_support(data)
    if mode == "live":
        if method == "POST" and args.data is None:
            raise CliError("this read requires --data JSON", 2)
        return out(call(s, method, path, read=True, json=data, **options))
    if method in ("GET", "HEAD") and not STATE_GET.search(path):  # dry-run GETs are browser-navigation URLs
        browser_only()
        preview(method, (WEB if path.startswith("/api/auth/") else API) + path, **options)
    else:
        if args.data is not None and (args.form or args.file):
            raise CliError("choose JSON or form data", 2)
        with ExitStack() as opened:
            files = {}
            for key, filename in kv(args.file).items():
                handle = opened.enter_context(open(filename, "rb"))
                files[key] = (os.path.basename(filename), handle, mimetypes.guess_type(filename)[0] or "application/octet-stream")
            if args.form or files:
                call(s, method, path, data=kv(args.form), files=files or None, **options)
            else:
                body = call(s, method, path, json=data, **options)
                if method == "GET": return out(body)  # the chatbot GET: its answer carries the chat id
    done("")


for _n, (_m, _r, _mode) in ACTIONS.items():
    _q = add(_n, action, f"{_m} {_r}" + ("" if _mode == "live" else " [opens a support chat: previews unless --confirm]" if STATE_GET.search("/" + _r) else " [browser navigation: preview only]" if _m in ("GET", "HEAD") else " [write, never run in verification: previews unless --confirm]"))
    _q.add_argument("ids", nargs="*", help="values for the {} parts of the route, in order")
    _q.add_argument("--param", action="append", default=[], metavar="KEY=VALUE", help="query parameter (repeatable)")
    _q.later(body_args, _q, False, "JSON request body")
    _q.add_argument("--header", action="append", default=[], metavar="KEY=VALUE", help="request header (repeatable, each KEY once)")
    if _mode == "dry-run":
        _q.add_argument("--form", action="append", default=[], metavar="KEY=VALUE", help="form field (repeatable, each KEY once)")
        _q.add_argument("--file", action="append", default=[], metavar="KEY=PATH", help="multipart upload field (repeatable, each KEY once)")


# --- task layer: the front door. Composites and the `listing` group; everything above stays reachable as `wallapop api NAME` or plain `wallapop NAME`.
paging(add("inbox", inbox, "my chats, newest first, with the account's unread counter; role = seller (my listing) or buyer", parent=sub)).add_argument("--unread", action="store_true", help="only chats with unread messages")
q = add("seller", seller, "a seller's profile, review summary and newest listings", parent=sub); q.add_argument("id"); q.add_argument("-n", "--limit", "--amount", "--count", "--max", type=limit, default=10, help="listings to show (1-500, default 10)")
q = add("pending-reviews", pending_reviews, "finished sales (as seller or buyer) still waiting for my review, with the sale id review-create takes", parent=sub)
q.add_argument("--days", type=int, default=30, help="only sales finished in the last N days (default 30)")
q.add_argument("--all", "--all-pages", action="store_true", help="read the next pages of the sales lists too and check up to 98 sales instead of 8 (up to 200 paced requests)")
lsub = sub.add_parser("listing", description="one of my listings: show, buyers, edit, reserve, unreserve, sold, pause, resume, renew, delete, photo-add, photo-delete, create").add_subparsers(dest="verb", required=True, metavar="VERB")
add("show", listing_show, "a listing's detail plus views and favourites", parent=lsub).add_argument("id")
add("buyers", table_read, READS["buyers"][1], parent=lsub, cmd="buyers", param=[]).add_argument("id")
paging(add("list", listings, "my active listings, the same as the `listings` task", parent=lsub), 50).add_argument("--sold", action="store_true", help="my sold listings instead")
q = add("edit", listing_edit, "change price, title or description, or turn shipping off; preview the requested fields offline, then build the complete update from the listing's edit form when executing with --confirm", parent=lsub)
q.add_argument("id"); q.add_argument("--price", type=price, help="new price in EUR"); q.add_argument("--title"); q.add_argument("--description")
q.add_argument("--no-shipping", action="store_true", help="turn shipping off on this listing")
for _v, _c, _h in (("reserve", "reserve", "mark reserved"), ("unreserve", "reserve", "clear the reservation"), ("sold", "sold", "mark sold outside Wallapop"),
                   ("pause", "deactivate", "hide the listing (Wallapop PRO required)"), ("resume", "activate", "show an on-hold listing again if eligible"), ("renew", "reactivate", "renew an expired listing"), ("delete", "delete", "delete the listing")):
    q = add(_v, item_state, _h + " (write: previews unless --confirm)", parent=lsub, cmd=_c, clear=_v == "unreserve"); q.add_argument("id")
    if _v == "sold": q.add_argument("--buyer", metavar="USER_ID", help=BUYER_HELP)
q = add("photo-add", photo_add, "append a photo (write: previews unless --confirm)", parent=lsub); q.add_argument("id"); q.add_argument("file"); q.add_argument("--order", type=int, required=True, help=PHOTO_ORDER_HELP)
q = add("photo-delete", photo_delete, "remove a photo (PICTURE_ID from `listing show` images[].id; write: previews unless --confirm)", parent=lsub); q.add_argument("id"); q.add_argument("picture_id")
q = add("create", create_item, "new listing from the main photo and the complete item JSON (fields: fixture docs/fixtures/create-item.json; write: previews unless --confirm)", parent=lsub)
q.add_argument("file"); body_args(q, True, "complete JSON item object")

TASK_GROUPS = (
    ("Start", (("doctor [--live]", "check setup and session offline (--live: one request)"), ("me", "my profile and account ID"), ("wallet", "my wallet balance"))),
    ("Find and buy", (("search [WORDS] [--min-price N] [--max-price N] [--category ID] [--condition C] [--distance-km N] [--shipping] [--order newest|most_relevance|price_low_to_high|price_high_to_low|closest] [-n N]", "search all listings"),
                      ("item ITEM_ID", "any listing's detail: description, price, seller, photos, modified_date"),
                      ("seller USER_ID [-n N]", "a seller's profile, review summary and newest listings"), ("categories", "category tree with IDs"),
                      ("favorites [-n N]", "items I favourited"), ("favorite ITEM_ID [--clear]", "favourite an item (--clear removes it)"),
                      ("saved-searches", "my saved search alerts"), ("saved-search-add WORDS", "save a search alert"), ("saved-search-delete SEARCH_ID", "delete a saved search"))),
    ("Chats", (("inbox [--unread] [-n N]", "my chats with the unread counter; role = seller (my listing) or buyer; ids for chat/reply"),
               ("chat CONVERSATION_ID [-n N]", "read a conversation by ID; omit -n unless a message count is requested"),
               ("offer CONVERSATION_ID | --offer-id ID [--accept|--decline|--counter EUR]", "a buyer's offer in a chat: price, status, actions; accept, decline or counter the one you read"), ("unread", "unread message counter only"),
               ("reply CONVERSATION_ID \"TEXT\"", "send one message, max 300 chars (quote the text)"),
               ("support \"QUERY\" [--chat CHAT_ID]", "ask Wallapop support's chat (max 255 chars) and print the reply; ticket subject 1-30 and description 60-240 chars"),
               ("archive|unarchive CONVERSATION_ID", "archive or restore a chat"), ("block|unblock USER_ID", "block a user (USER_ID = inbox with_id)"))),
    ("My listings", (("listings [--sold] [-n N]", "list my active listings; use listings --sold for sold listings"),
                     ("listing show ITEM_ID", "detail plus views and favourites"), ("listing buyers ITEM_ID", "see who asked about this listing"),
                     ("listing edit ITEM_ID [--price EUR] [--title T] [--description D] [--no-shipping]", "change a listing's price, title or description, or turn its shipping off; offline preview"),
                     ("listing reserve|unreserve ITEM_ID", "preview with listing reserve ITEM_ID or listing unreserve ITEM_ID"), ("listing sold ITEM_ID [--buyer USER_ID]", "mark sold outside Wallapop; --buyer: record an in-person sale to that user, to review it later"),
                     ("listing pause|resume ITEM_ID", "pause with Wallapop PRO or resume an eligible on-hold listing"), ("listing renew ITEM_ID", "renew an expired listing"), ("listing delete ITEM_ID", "delete it"),
                     ("listing photo-add ITEM_ID FILE --order N", "add a photo"), ("listing photo-delete ITEM_ID PICTURE_ID", "remove a photo"),
                     ("listing create FILE --data JSON", "publish a new listing from the complete item JSON"))),
    ("Sales and shipping", (("sales-ongoing", "ongoing sale requests"), ("deliveries [--buyer]", "ongoing shipments I send as seller; --buyer: the ones I am receiving as buyer"),
                            ("delivery REQUEST_ID [--by transaction]", "tracking of one shipment"),
                            ("ship REQUEST_ID [--mode MODE | --reject]", "how a sale can be sent; --mode chooses one: accepts the sale and creates its label; --reject refuses it"),
                            ("dispute REQUEST_ID", "a buyer's dispute: status, claim, return deadline"), ("dispute-accept DISPUTE_ID", "accept it (agree to the return)"),
                            ("dispute-escalate DISPUTE_ID \"REASON\"", "contest it, Wallapop decides (60-1000 chars)"), ("reviews [--user USER_ID]", "reviews I received, or another user's"),
                            ("pending-reviews [--days N] [--all]", "sales I still have to review, with their SALE_ID"), ("review-create SALE_ID --stars 1-5 [--comment T]", "review the other party; SALE_ID from pending-reviews (an item or chat id of the sale also works)"))),
    ("Maintenance", (("drift [--live]", "has the site changed since the saved fixtures"),
                     ("selftest [--live]", "check all read tasks with fixtures or with the live site"))),
)


HELP_NOTES = r"""- `chats`, `chat` and `unread` keep their layout for scripts.
- `selftest --live`: exit 4 outcome drift names the field; an optional field of the wrong type only warns. `drift --live` reports a change: update the inventory (COVERAGE.md) before trusting old routes.
- Endpoint to command: docs/inventory.tsv; docs/fixtures/NAME.json shows a request's inputs (no fixture: never established, or it takes none).
- Listing wizard: upload-next-step, upload-draft-photo, item-form-components, create-item; categories and brands: categories, attributes-brand-options."""

p.description = "Wallapop for agents and scripts: the web app's own API with your logged-in session.\n" + "".join(
    f"\n{g}:\n" + "".join(f"  {u}\n      {h}\n" for u, h in rows) for g, rows in TASK_GROUPS) + (
    "\nStart with `wallapop --json doctor` (offline). Never try a login to find out: the session renews by use and lapses after a month unused; with"
    "\ndata.next_step set, the user signs in at es.wallapop.com in that Chrome.\n"
    "\nWrites (reply, listing edit/reserve/sold/delete, favorite, block, review-create...) only preview: add --confirm to execute.\n"
    "Add it only to the exact preview the user approved (each further message too). Exit 6: read the item or chat back, never resend.\n"
    "Exit 5: wait out the cool-down (doctor shows it), never loop. pending-reviews: add --all when `unchecked` is above 0 or `truncated`.\n"
    "A run sends at most 20 requests and answers next_cursor (--cursor resumes); --all lifts it to 200 and ignores -n; never loop a live read.\n"
    "In a pipe use `set -o pipefail`, and never cut --json with head: use -n.\n"
    f"Advanced commands ({len(HELP)}): `wallapop api --help`; run one as `wallapop api NAME` (or plain `wallapop NAME`). Arguments: `wallapop COMMAND --help`." + "\n" + HELP_NOTES)


def fail(e):
    wrote = write_happened()
    if STAGES and STAGES[-1]["landed"]: wrote = None  # the last write was accepted and then something failed: nothing shows what it did
    if wrote is None:  # also when blocked after the write was sent (the cool-down stays stored)
        wait = f"{e.hint}; then " if e.code == 5 else ""
        e = CliError(str(e), 6, e.http, f"not confirmed, the write may have landed: {wait}read it back (`wallapop item ID`, `wallapop listings` after a create, `wallapop chat ID` or `wallapop offer ID`) before repeating anything")
    if run.json:
        code = "upstream" if wrote is None else e.outcome or SLUG.get(e.code, "error")
        emit(ok=False, outcome="unconfirmed" if wrote is None else code, exit_code=e.code, error={"code": code, "message": redact_text(str(e)), "retryable": e.code == 4 and not STAGES and (e.http == 408 or not 400 <= (e.http or 0) < 500) and e.outcome not in ("drift", "not_available"),
                                                               "write_happened": "unknown" if wrote is None else wrote, "writes": STAGES or None,
                                                               "next_step": e.hint or NEXT_STEP.get(e.code),
                                                               "http": e.http, "hint": e.hint})
    else: print(redact_text(f"error: {e}") + (f"\nhint: {e.hint}" if e.hint else ""), file=sys.stderr)
    return e.code


def main():
    signal.signal(signal.SIGTERM, signal.default_int_handler)  # a stopped write still gets its envelope
    DRIFT_WARNINGS.clear()
    STAGES.clear()
    argv = sys.argv[1:]
    run.json = "--json" in argv
    try:
        if (i := next((i for i, a in enumerate(argv) if not a.startswith("-") and argv[i - 1:i] != ["--fields"]), None)) is not None and argv[i] == "api":  # advanced layer: `api NAME` = `NAME`
            argv = argv[:i] + argv[i + 1:]
            if not any(not a.startswith("-") for a in argv[i:]):
                return (emit(data=HELP) if run.json else print("\n".join([f"{n:<44} {h}" for n, h in HELP.items()] + ["", "run one as `wallapop api NAME ...` or `wallapop NAME ...`; arguments: `wallapop NAME --help`"]))) or 0
        ARGV[:] = argv
        args = p.parse_args(argv); run.confirm, run.json, run.fields = args.confirm and not args.dry_run, args.json, args.fields
        run.strict_drift = args.strict_drift and not args.soft_drift
        check_ids(args)
        run.all = getattr(args, "all", False)
        if args.dry_run and args.fn in WALKERS:  # rule 16: the estimate is the run's ceiling, nothing is sent
            asked = {chats: 1, inbox: 2, search: max_requests()}.get(args.fn) or getattr(args, "limit", max_requests())  # a search page can be empty; the others have at least one row
            extra = 2 if args.fn is seller else 0  # the profile and the review summary, besides the listing pages
            n = extra + (max_requests() if run.all else min(max_requests(), asked))
            return out({"estimated_requests": n, "max_requests": max_requests() + extra, "note": "upper bound: a run stops at the end of the list"}) or 0
        run.command = "listing " + args.verb if hasattr(args, "verb") else args.cmd
        if opt := argv_secret(args):  # process arguments are visible to every local user and land in shell history
            raise CliError(f"{opt} carries a secret-looking key or value; refused", 2, hint="pass the JSON body with --data-stdin (auth headers come from the session; passwords: password-change --password-stdin)")
        if args.fn in (pn_publish, mark_read) and (missing := [f"WALLAPOP_PUBNUB_{k.upper()}" for k, v in PUBNUB.items() if not v]):
            raise CliError(f"{args.cmd} needs {' and '.join(missing)}", 2, hint=f"set them in {CONFIG_FILE}: the public PubNub keys in Wallapop's web bundle")
        if getattr(args, "data_stdin", False): args.data = sys.stdin.read()
        session = None if args.cmd in ("doctor", "drift") else LazySession()
        return args.fn(session, args) or 0
    except CliError as e:
        return fail(e)
    except requests.RequestException as e:
        return fail(CliError(f"network error: {type(e).__name__}", 4))  # never print the URL: PubNub calls carry an auth token
    except (KeyError, ValueError, TypeError) as e:
        return fail(CliError(f"unexpected response shape or input ({type(e).__name__})", 1, hint="check the endpoint fixture and command help"))
    except KeyboardInterrupt:
        return fail(CliError("interrupted", 1, hint="run the command again"))
    except Exception as e:  # noqa: BLE001 -- no raw traceback: its message can carry a response body
        return fail(CliError(f"unexpected error ({type(e).__name__})", 1))


if __name__ == "__main__":
    sys.exit(main())
