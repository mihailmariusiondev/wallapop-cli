"""My listings, sales, reviews, shipments and disputes."""
import json
import re
import time
import urllib.parse
import uuid

from .base import API, UPLOAD_V2, CliError, done, fields, max_requests, note, out, run, when
from .chats import money
from .session import call, drift_error, get, object_body, page_rows, preview, upload, write_result


def sales(s, whole=False, since=0):
    """My finished sales and purchases, newest first: the first page of each list the web's review prompts come from; whole: its next pages too, back to `since` (ms)."""
    rows, s.sales_reads = [], 0
    s.unread_sales = []  # the last date read of each list the site cut
    for role in ("seller", "buyer"):
        number = 0
        last = (20 if run.all else 8) - 1  # pages per list, so a run stays inside its request ceiling
        for read in range(last + 1):
            d = get(s, f"/bff/sales/as_{role}", **({"page": number} if number else {}))
            s.sales_reads += 1
            page = [{**x, "role": role} for x in d.get("sales") or []]
            rows += page
            number = d.get("next_page")
            if not (number and page): break
            oldest = min((x["finished_at"] for x in page if x.get("finished_at")), default=0)
            if not whole or oldest < since or read == last:
                s.unread_sales.append(oldest)
                break
    return sorted(rows, key=lambda x: x.get("finished_at") or 0, reverse=True)


def sale_keys(x):
    item = fields(x.get("item"))
    return {x.get("id"), x.get("item_id"), x.get("item_id_hash"), item.get("id"), item.get("hash"), *(x.get("item_ids") or [])} - {None}


def resolve_sale(s, ident):
    """A sale id passes; an item id or a chat id resolves to the one sale of that item. Anything else (a delivery request id) is refused with the way to the sale id."""
    rows, keys = sales(s), {ident}
    found = {x["id"]: x for x in rows if ident in sale_keys(x)}
    if not found:  # maybe a chat id: its item is the key
        try: item = fields(get(s, f"/bff/messaging/conversation/{ident}", max_messages=1).get("item"))
        except CliError as e:
            if e.code != 4 or e.http is None: raise  # an id that is no chat answers 404, or even 500; drift and network errors are not that
            item = {}
        keys |= {item.get("id"), item.get("hash")} - {None}
        found = {x["id"]: x for x in rows if keys & sale_keys(x)}
    if not found and s.unread_sales:  # an older sale, as `pending-reviews --all` lists it
        found = {x["id"]: x for x in sales(s, whole=True) if keys & sale_keys(x)}
    if len(found) > 1: raise CliError(f"{ident} matches {len(found)} sales", 2, hint="pass one sale id: " + ", ".join(found))
    if not found: raise CliError(f"{ident} is not a sale id, nor the item or chat of one of my sales", 2, hint="the sale id is the `sale_id` of `wallapop pending-reviews` (or `id` in `wallapop api bff-sales-as-seller|bff-sales-as-buyer`); delivery request ids are not sale ids")
    return next(iter(found.values()))


def review_create(s, args):
    """Preview POST /api/v3/reviews. The web sends twenty rating points per star. ID: a sale id, or the item or chat of one of my sales (resolved with two reads, also in the preview)."""
    sale = resolve_sale(s, args.sale_id)
    note(f"[sale] {sale['id']} {sale['role']} {fields(sale.get('item')).get('title', '')!r}")
    call(s, "POST", "/api/v3/reviews", json={"id": str(uuid.uuid4()), "sale_id": sale["id"], "comment": args.comment, "rating": args.stars * 20})
    done("", sale_id=sale["id"])


# --- my listings ----------------------------------------------------------------------------------

def listings(s, args):
    rows, cursor = page_rows(s, "/api/v3/user/items" if not args.sold else "/api/v3/user/items/sold", args.limit, args.cursor)
    out(rows, next_cursor=cursor)


def listing_show(s, args):
    """Task: a listing's detail plus its views/favourites counters."""
    out({"item": get(s, f"/api/v3/items/{args.id}"), "counters": get(s, f"/api/v3/items/{args.id}/counters")})


def listing_edit(s, args):
    """Task: change price, title or description, or turn shipping off. Builds the complete update the web sends (by hand: `wallapop edit --help`) from the
    item-edit view and the form components, so nothing else on the listing changes; previews unless --confirm."""
    changes = {k: v for k, v in (("title", args.title), ("description", args.description), ("price_amount", args.price)) if v is not None}
    if not changes and not args.no_shipping: raise CliError("give at least one of --price, --title, --description, --no-shipping", 2)
    item_id = urllib.parse.quote(args.id, safe="")
    path = f"/api/v3/items/{item_id}"
    if not run.confirm:
        preview("PUT", API + path, json={"attributes": changes, **({"delivery": {"allowed_by_user": False}} if args.no_shipping else {})}, headers=UPLOAD_V2)
        return done("", deferred="The complete update is built from the current listing and its edit form at execution.")
    it = get(s, f"/api/v3/items/{item_id}/edit", language="es")
    leaf = it["taxonomy"][-1]["id"]
    form = call(s, "POST", "/api/v3/items/upload/components", read=True, json={"fields": {"id": args.id, "category_leaf_id": leaf}, "mode": {"action": "edit", "id": str(uuid.uuid4())}})
    attrs = {}
    for c in form["components"]:
        v = (c.get("data") or {}).get("value")
        if v in (None, "", []) or c.get("type") in ("custom", "lock"): continue
        pick = lambda o: o["id"] if isinstance(o, dict) else o  # dropdown/combo values are options: the update takes their id
        attrs[c["id"]] = ([pick(o) for o in v] if c["data"].get("is_multiple") else pick(v[0])) if isinstance(v, list) else pick(v)
    if missing := [k for k in changes if k not in attrs]:
        raise CliError(f"the edit form has no {', '.join(missing)} field for this listing; build the update by hand (`wallapop api edit --help`)", 1)
    attrs.update(changes)
    if "price_amount" in attrs: attrs["price_amount"] = float(attrs["price_amount"])
    ship, loc = it.get("shipping") or {}, it["location"]
    delivery = {"allowed_by_user": bool(ship.get("user_allows_shipping")) and not args.no_shipping, "cost_configuration_id": ship.get("cost_configuration_id")}
    if (kg := ((it.get("type_attributes") or {}).get("up_to_kg") or {}).get("value")) is not None:
        delivery["max_weight_kg"] = int(w) if (w := float(kg)).is_integer() else w  # the edit view answers a string ("20.0"); the web sends the number of its weight tier
    body = {"attributes": attrs, "category_leaf_id": leaf, "apply_discount": False, "location": {"latitude": loc["latitude"], "longitude": loc["longitude"], "approximated": False},
            "delivery": delivery, "pictures": [{"id": im["id"], "order": i} for i, im in enumerate(it.get("images") or [])]}
    write_result(call(s, "PUT", path, json=body, headers=UPLOAD_V2))


def pending_reviews(s, args):
    """Task: sales of the last --days days that I have not reviewed yet. The web decides it the same way: api/v3/reviews/sales/ID lists the reviews of a sale
    (404 when none can exist, e.g. sold outside Wallapop) and I am pending while none is mine. The old api/v3/user/items/review stays [] for the web's prompts."""
    cutoff = (time.time() - args.days * 86400) * 1000
    todo = [x for x in sales(s, run.all, cutoff) if x.get("user") and (x.get("finished_at") or 0) >= cutoff]
    cap = (max_requests() - s.sales_reads - 1) // 2  # a check and a name lookup per sale, after the list pages and /me
    me = get(s, "/api/v3/users/me")["id"] if todo else None
    rows = []
    for x in todo[:cap]:
        try: reviews = get(s, f"/api/v3/reviews/sales/{x['id']}")
        except CliError as e:
            if e.http == 404: continue
            raise
        if me in {r.get("from_user_id") for r in reviews}: continue
        who = fields(get(s, f"/bff/sales/{x['id']}/create-review").get("to_user"))
        item = fields(x.get("item"))
        rows.append({"sale_id": x["id"], "role": x["role"], "type": x.get("type"), "item_id": item.get("hash") or x.get("item_id"), "item": item.get("title"),
                     "with": who.get("name"), "with_id": who.get("user_id") or fields(x["user"]).get("hash"), "finished": when(x["finished_at"]), "status": x.get("transaction_status")})
    older = any(at >= cutoff for at in s.unread_sales)  # an unread next page may hold sales of these --days too
    if older: note("the site has more sales of these days than were read" + ("" if run.all else " (--all reads its next pages)") + ": this list is not whole")
    out(rows, [f"{r['sale_id']}  {r['finished']}  {r['role']:<6} {r['type']:<8} {str(r['with'])[:18]:<18} | {str(r['item'])[:40]}" for r in rows] + [f"{len(rows)} sales to review, {len(todo) - min(len(todo), cap)} not checked" + (" (--all checks more)" if len(todo) > cap and not run.all else "")],
        unchecked=len(todo) - min(len(todo), cap), truncated=len(todo) > cap or older)


def edit(s, args):
    body = object_body(args.data)
    if args.photo:
        return upload(s, f"/api/v3/items/{args.id}", args.photo, item=body, method="PUT")
    response = call(s, "PUT", f"/api/v3/items/{args.id}", json=body, headers=UPLOAD_V2)
    write_result(response)


def photo_add(s, args):
    upload(s, f"/api/v3/items/{args.id}/picture2", args.file, data={"order": str(args.order)})


def photo_delete(s, args):
    call(s, "DELETE", f"/api/v3/items/{args.id}/picture/{args.picture_id}")
    done(f"photo {args.picture_id} removed from {args.id}", id=args.id)


def item_state(s, args):
    command, item_id = args.cmd, args.id
    path = f"/api/v3/items/{item_id}"
    if command == "delete":
        return write_result(call(s, "DELETE", path))
    if command == "sold" and args.buyer is not None:  # the web records this sale instead of "sold outside", never both
        sale_id = str(uuid.uuid4())
        call(s, "POST", "/api/v3/sales", json={"item_id": item_id, "buyer_user_id": args.buyer, "type": "F2F", "sale_id": sale_id})
        return done(f"sale {sale_id} recorded; review the buyer with: wallapop review-create {sale_id} --stars N", sale_id=sale_id)
    if run.confirm and command == "deactivate":
        # The web catalog derives Pro eligibility from the profile's featured flag.
        profile = get(s, "/api/v3/users/me")
        if profile.get("featured") is not True:
            raise CliError(f"{run.command}: not available for this account (requires Wallapop PRO)",
                           4, outcome="not_available",
                           hint="check Pause or Activate availability in your Wallapop catalog")
    action = "inactivate" if command == "deactivate" else command
    body = {"reserved": not args.clear} if command == "reserve" else {} if command != "sold" else None
    write_result(call(s, "PUT", f"{path}/{action}", json=body))


def bulk_delete(s, args):
    ids = args.ids
    if len(ids) > 40: raise CliError("bulk-delete accepts at most 40 IDs", 2)
    call(s, "DELETE", "/api/v3/items", json={"ids": ids})
    done(f"bulk-delete: {len(ids)} items", ids=ids)


def create_item(s, args):
    upload(s, "/api/v3/items", args.file, item=object_body(args.data))


def upload_draft_photo(s, args):
    upload(s, f"/api/v3/upload/{args.id}/pictures", args.file)


# --- shipping, sales, money, subscriptions --------------------------------------------------------

def deliveries(s, args):
    d = get(s, f"/bff/delivery/deliveries/ongoing/{'as_buyer' if args.buyer else 'as_seller'}")["ongoing_deliveries"]
    rows = [{"request_id": x["request_id"], "status": x["status"], "mode": x.get("handover_mode"), "item": fields(x.get("item")).get("name") or fields(x.get("bundle")).get("title"), "buyer": fields(x.get("buyer")).get("name"), "seller": fields(x.get("seller")).get("name")} for x in d]
    out(rows, [f"{r['request_id']} {r['status']} {r['item']}" for r in rows] + [f"{len(rows)} ongoing as {'buyer' if args.buyer else 'seller'}"])


def delivery(s, args):
    out(get(s, "/bff/delivery/transaction-tracking-details", **{"requestId" if args.by == "request" else "transactionId": args.id}))


def dispute(s, args):
    """A buyer's dispute on one of my shipments: tracking -> dispute id (deeplink d=) -> summary."""
    track = get(s, "/bff/delivery/transaction-tracking", requestId=args.id)
    link = next((x for x in re.findall(r"wallapop://selfservice/dispute\?[^\"']+", json.dumps(track))), None)
    if not link: return out({"dispute": None}, [f"{args.id}: no dispute"])
    q = urllib.parse.parse_qs(link.split("?", 1)[1])
    if not q.get("d"): raise drift_error("GET", "dispute link", "no dispute id (d=) in it; open this shipment in the app")
    d = get(s, f"/bff/delivery/self_service/disputes/{q['d'][0]}/summary")
    ret = fields(d.get("delivery_return_info"))
    lines = [f"dispute {d.get('id')}  status: {d.get('status')}  opened {d.get('created_at')}"
             + ("  (seller answers within 72 h, then Wallapop mediates)" if d.get("status") == "created" else ""),
             f"buyer: {d.get('description')}", f"photos: {len(d.get('photo_urls') or [])}"]
    if ret: lines.append(f"return: {ret.get('status')}  {ret.get('carrier_name')} {ret.get('tag')}  buyer drops off by {ret.get('deliver_to_carrier_deadline')}")
    out(d, lines)


def ship(s, args):
    """Task: how a sale leaves, as the web's shipping screen does it: the options the site offers for this request; --mode picks one (POST seller/requests/ID/accept),
    --reject refuses the sale (PATCH seller/requests/ID)."""
    rid = urllib.parse.quote(args.id, safe="")
    if args.reject:
        if args.mode or args.carrier: raise CliError("--reject goes alone", 2)
        call(s, "PATCH", f"/api/v3/delivery/seller/requests/{rid}", json={"status": "rejected"})
        return done(f"{args.id}: sale request rejected", request_id=args.id)
    modes = [{"mode": m["drop_off_mode"], "carrier": det.get("carrier"), "seller_cost": money(m.get("seller_costs")), "restrictions": m.get("restrictions"), "office_missing": bool(det.get("selection_required") and not det.get("last_address_used"))}
             for m in get(s, f"/api/v3/delivery/carrier-drop-off-mode/request/{rid}")["drop_off_modes"] for det in [fields(m.get(f"{m['drop_off_mode'].lower()}_details"))]]
    if not args.mode:
        if args.carrier: raise CliError("--carrier goes with --mode", 2)
        return out(modes, [f"{m['mode']}  {m['carrier']}  costs me {m['seller_cost']} EUR  {m['restrictions'] or ''}" for m in modes] or ["the site offers no way to ship this request"])
    found = [m for m in modes if m["mode"] == args.mode and args.carrier in (None, m["carrier"])]
    if len(found) != 1:
        raise CliError(f"{len(found)} options are {args.mode}{f' with {args.carrier}' if args.carrier else ''}", 2, hint="the site offers " + (", ".join(f"--mode {m['mode']} --carrier {m['carrier']}" for m in modes) or "none for this request"))
    if not found[0]["carrier"]: raise drift_error("GET", "drop_off_modes", f"{args.mode} names no carrier")
    if found[0]["office_missing"]: raise CliError(f"{args.mode} needs a drop-off office first", 2, hint="see `wallapop api bff-delivery-carrier-offices-dropoff --help` and `wallapop api add-carrier-office-address --help`")
    call(s, "POST", f"/api/v3/delivery/seller/requests/{rid}/accept", json={"drop_off_mode": args.mode, "carrier": found[0]["carrier"], "transaction_id": str(uuid.uuid4())})
    done(f"{args.id}: {args.mode} with {found[0]['carrier']}", request_id=args.id)


def delivery_write(s, args):
    c = args.cmd
    if c == "delivery-cancel": call(s, "DELETE", f"/api/v3/delivery/transaction/{args.id}/cancel/by_seller")
    elif c == "delivery-quality-approve": call(s, "PATCH", f"/api/v3/delivery/dispute/{args.id}/quality-check/seller/approve")
    elif c == "delivery-quality-report": call(s, "PATCH", f"/api/v3/delivery/dispute/{args.id}/quality-check/seller/report-issue")
    elif c == "dispute-accept": call(s, "PATCH", f"/api/v3/delivery/disputes/{args.id}", json={"status": "accepted by seller"})
    elif c == "dispute-escalate":
        if not 60 <= len(args.reason.strip()) <= 1000: raise CliError("dispute-escalate: the reason must be 60-1000 characters", 2)
        call(s, "PATCH", f"/api/v3/delivery/disputes/{args.id}", json={"status": "escalated by seller", "reason": args.reason.strip()})
    done(f"{c} {args.id}: ok", id=args.id)


def profile_image(s, args):
    """POST /api/v3/users/me/image or /cover-image (multipart `image`): changes the PUBLIC profile, so dry-run only."""
    upload(s, f"/api/v3/users/me/{'image' if args.cmd == 'profile-image' else 'cover-image'}", args.file)


def seller_requests(s, args):
    out(get(s, "/api/v3/delivery/seller/requests", buyer_user_hash=args.buyer, item_hash=args.item))
