"""Find and buy: search, listings of others, sellers, favourites, saved searches, plain reads."""
import json
import urllib.parse
import uuid

from .base import CliError, done, fields, max_requests, out, query_values, redact, run
from .session import call, get, page_rows, upload


def wallet(s, args):
    w = get(s, "/api/v3/payments/wallets/main/")
    if run.json: return out(w)
    out(w, [f"wallet {w['amount']:.2f} {w['currency']}" + ("  [blocked]" if w.get("blocked") else "")])


# --- search / public reads ------------------------------------------------------------------------

def search(s, args):
    """Whole server pages until at least --limit rows (every page with --all) or 20 requests (200 with --all); next_cursor continues exactly after the last row returned."""
    cursor, rows, seen = args.cursor, [], {args.cursor}
    if not cursor:
        p = {"keywords": args.keywords, "source": "search_box", "order_by": args.order, "search_id": str(uuid.uuid4()), "search_country": "ES", "section_type": "organic_search_results"}
        for k, v in (("min_sale_price", args.min_price), ("max_sale_price", args.max_price), ("category_id", args.category), ("condition", args.condition), ("distance_in_km", args.distance_km)):
            if v is not None: p[k] = v
        if args.shipping: p["shipping"] = "true"
        p.update(query_values(args.param))
        d = get(s, "/api/v3/search/section", **p)
    else:
        d = get(s, "/api/v3/search/section", next_page=cursor)
    while True:
        page = d["data"]["section"]["items"]
        rows.extend(page)
        cursor = fields(d.get("meta")).get("next_page")
        if not isinstance(cursor, str): cursor = None
        if not cursor or (len(rows) >= args.limit and not run.all) or len(seen) >= max_requests():  # an empty page with a cursor is not the end: `newest` pages by dates
            break
        if cursor in seen: raise CliError("pagination cursor repeated", 4)
        seen.add(cursor)
        d = get(s, "/api/v3/search/section", next_page=cursor)
    rows = [{"id": i["id"], "title": i["title"], "price": i["price"]["amount"], "currency": i["price"]["currency"], "seller_id": i["user_id"], "reserved": bool(fields(i.get("reserved")).get("flag")), "url": f"https://es.wallapop.com/item/{i['web_slug']}"} for i in rows]
    if run.json: return out(rows, next_cursor=cursor)
    out(rows, [f"{r['price']:>8.2f} {r['currency']}  {r['title'][:60]}\n         {r['id']} seller {r['seller_id']} {r['url']}" for r in rows] + [f"{len(rows)} results"], next_cursor=cursor)


def item(s, args):
    it = get(s, f"/api/v3/items/{args.id}")
    if run.json: return out(it)
    out(it, [f"{it['title']['original']} | {it['price']['cash']['amount']} {it['price']['cash']['currency']} | seller {it['user']['id']} | {it['share_url']}\n{it['description']['original']}"])


def search_image(s, args):
    upload(s, "/api/v3/search/query-image", args.file)


def user_items(s, args):
    body, nxt = page_rows(s, f"/api/v3/users/{args.id}/items", args.limit, args.cursor, order_by="newest")
    rows = [{"id": i.get("id"), "title": i.get("title"), "price": fields(i.get("price")).get("amount"), "url": f"https://es.wallapop.com/item/{i.get('web_slug') or i.get('slug')}"} for i in body]
    out(rows, [f"{r['price']} {r['title']}\n      {r['id']} {r['url']}" for r in rows] + [f"{len(rows)} items"], next_cursor=nxt)


def seller(s, args):
    """Task: is this seller trustworthy? Profile, review summary and the first page of their listings."""
    uid = urllib.parse.quote(args.id, safe="")
    items, more = page_rows(s, f"/api/v3/users/{uid}/items", args.limit, order_by="newest")
    out({"user": get(s, f"/api/v3/users/{uid}"), "reviews": get(s, f"/api/v3/users/{uid}/reviews/summary"),
         "items": [{"id": i.get("id"), "title": i.get("title"), "price": fields(i.get("price")).get("amount")} for i in items[:args.limit]],
         "truncated": bool(more) or len(items) > args.limit, "next_cursor": None})


def delivery_for(s, args):
    out(get(s, "/api/v3/delivery/transactions", user_id=args.user, item_id=args.item))


def reviews(s, args):
    uid = args.user or get(s, "/api/v3/users/me")["id"]
    rows = get(s, "/bff/sales/reviews/user-profile", user_id=uid, page=args.page, order_by=args.order)
    out(rows, truncated=bool(rows), next_cursor=args.page + 1 if rows else None)  # the answer names neither total nor page size: only an empty page is the end


def categories(s, args):
    rows = []
    def walk(nodes, depth):
        if not isinstance(nodes, list):
            return
        for n in nodes:
            if isinstance(n, dict):
                rows.append({"id": n.get("id"), "name": n.get("name"), "depth": depth})
                walk(n.get("subcategories"), depth + 1)
    walk(get(s, "/api/v3/categories")["categories"], 0)
    out(rows, [f"{'  ' * r['depth']}{r['id']} {r['name']}" for r in rows])


# --- favourites, follows, saved searches ----------------------------------------------------------

def favorites(s, args):
    body, nxt = page_rows(s, "/api/v3/user/items/favorited", args.limit, args.cursor, order_by="newest")
    rows = [{"id": i.get("id"), "title": i.get("title"), "price": fields(i.get("price")).get("amount"), "seller_id": i.get("user_id")} for i in body]
    out(rows, [f"{r['id']} {r['price']} {r['title']}" for r in rows] + [f"{len(rows)} favourites"], next_cursor=nxt)


def favorite_lists(s, args):
    out(get(s, "/api/v3/favorite-lists").get("data", []))


def favorite_set(s, args):
    call(s, "PUT", f"/api/v3/items/{args.id}/favorite", json={"favorited": not args.clear})
    done(f"{args.cmd} {args.id}: ok", id=args.id)


def follow(s, args):
    call(s, "PUT", f"/api/v3/users/{args.id}/favorite", json={"favorited": not args.clear})
    done(f"{args.cmd} {args.id}: ok", id=args.id)


def saved_searches(s, args):
    d = get(s, "/api/v3/searchalerts/savedsearch")
    out(d, [json.dumps(x, ensure_ascii=False) for x in redact(d)] + [f"{len(d)} saved searches"])


def saved_search_set(s, args):
    if args.cmd == "saved-search-add": call(s, "POST", "/api/v3/searchalerts/savedsearch?" + urllib.parse.urlencode({"keywords": args.keywords, "order_by": "newest"}))
    else: call(s, "DELETE", f"/api/v3/searchalerts/savedsearch/{args.id}")
    done(f"{args.cmd}: ok")


# --- table-driven endpoints ------------------------------------------------------------------------
# Reads: name -> (path with {id}/{me}, help, takes an id argument). Own-data writes run live; "gated" writes move money or reach a real
# person / the public profile. Bodies come from the web bundle.
READS = {
    "me": ("/api/v3/users/me", "my profile", False),
    "user": ("/api/v3/users/{id}", "any user's public profile", True),
    "user-reviews": ("/api/v3/users/{id}/reviews/summary", "any user's review summary", True),
    "counters": ("/api/v3/items/{id}/counters", "views / favourites / conversations of one of my listings", True),
    "buyers": ("/api/v3/items/{id}/conversation-users", "users who chatted about one of my listings", True),
    "sales-ongoing": ("/api/v3/sales/ongoing", "ongoing sale requests", False),
    "purchases": ("/api/v3/web/items/mine/purchases", "my paid promotions (bumps) per listing", False),
    "subscriptions": ("/api/v3/subscriptions", "Wallapop Pro subscription tiers", False),
    "bumps": ("/api/v3/catalog-management/slots-info", "listing slots", False),
    "payment-cards": ("/api/v3/payments/cards", "my payment card on file (number alias only)", False),
    "stripe-cards": ("/api/v3/payments/c2b/stripe/payment_methods/cards", "my Stripe cards (Pro subscriptions)", False),
    "bank-account": ("/api/v3/payments/bank_accounts/main", "my payout bank account (IBAN masked by the API)", False),
    "payments-status": ("/api/v3/payments/user/flows/status", "wallet in/outflow and KYC status", False),
    "billing-info": ("/api/v3/payments/billing-info/me", "my invoicing data (404 = none)", False),
    "packs": ("/api/v3/payments/packs", "purchasable promotion packs", False),
    "products": ("/api/v3/payments/products", "payment products catalogue", False),
    "pay-per-listing-landing": ("/api/v3/pay-per-listing/landing", "pay-per-listing terms (pass --param item_id=ID)", False),
    "perks": ("/api/v3/payments/perks/me", "my perks", False),
    "loyalty": ("/api/v3/promotions/loyalty/profile", "loyalty balance", False),
    "account-type": ("/api/v3/user/type", "account type and pending verification flags", False),
    "bumps-balance": ("/api/v3/visibility/bumps/{me}/balance", "bump balance per subscription for a user ID", True),
    "bumps-scheduled": ("/api/v3/visibility/bumps/scheduled", "scheduled bumps (Pro accounts; others get 422)", False),
    "item-actions": ("/api/v3/items/{id}/actions-allowed", "what the site lets me do with one of my listings", True),
    "claim-status": ("/api/v3/delivery/transactions/{id}/claim_period/status", "claim period of a shipping transaction", True),
    "calls": ("/api/v3/protool/calls", "Pro phone-call leads (empty for non-Pro)", False),
    "stripe-setup-intent": ("/api/v3/payments/c2b/stripe/setup_intent_secret", "preview the Stripe setup-intent flow for adding a card (dry-run only)", False),
    "delivery-rules": ("/bff/delivery/rules", "shipping rules", False),
    "delivery-type": ("/bff/delivery/type?category_id={id}", "shipping type available for a category id", True),
    "delivery-item-detail": ("/bff/delivery/items/{id}/detail/item-detail", "shipping detail of an item", True),
    "weight-tiers": ("/api/v3/delivery/weight/tiers/with-suggestion", "parcel weight tiers", False),
    "balance-history": ("/bff/delivery/wallets/balance_history?page=0", "wallet movements", False),
    "buyer-requests": ("/api/v3/delivery/buyer/requests", "my shipping requests as buyer (needs --param seller_user_hash=.. --param item_hash=..)", False),
    "interaction-routing": ("/api/v3/payments/charges/{id}/interaction-routing", "where a shipping transaction's help flow routes", True),
    "item-edit": ("/api/v3/items/{id}/edit?language=es", "edit-form view of one of my listings", True),
    "item-vertical": ("/api/v3/items/{id}/vertical", "vertical (cars/real estate/consumer goods) of a listing", True),
    "item-purchases": ("/api/v3/items/{id}/active-purchases", "active promotions on one listing", True),
    "reactivation-products": ("/api/v3/web/items/{id}/available-reactivation-products", "products that can reactivate an expired listing", True),
    "savedsearch-hits": ("/api/v3/searchalerts/savedsearch/alerts/total-hits", "new-hit counter of my saved searches", False),
    "suggest": ("/api/v3/suggesters/nonlocated?keyword={id}", "keyword suggestions (ID = the typed text)", True),
    "unsubscribe-reasons": ("/api/v3/users/me/unsubscribe/reason?language=es", "reasons offered when deleting the account", False),
    "user-follow-state": ("/api/v3/users/{id}/favorite", "do I follow this user", True),
    "followed-users": ("/api/v3/users/me/users/favorites", "users I follow", False),
    "nav-categories": ("/api/v3/navigation/categories", "navigation category tree", False),
    "search-filters": ("/api/v3/search/filters/regular-filters?keywords={id}&source=search_box", "filters the search page offers for a keyword", True),
    "search-components": ("/api/v3/search/components?keywords={id}&source=search_box", "search page components for a keyword", True),
    "favorite-list-items": ("/api/v3/favorite-lists/{id}", "items of one favourite list", True),
    "archived-messages": ("/api/v3/instant-messaging/archive/conversation/{id}/messages", "messages in an archived conversation", True),
}


def table_read(s, args):
    path, _, _ = READS[args.cmd]
    path = path.format(id=urllib.parse.quote(str(getattr(args, "id", "")), safe=""), me=urllib.parse.quote(str(getattr(args, "id", "")), safe=""))
    out(get(s, path, **query_values(args.param)))


def favorite_list_write(s, args):
    """Favourite lists are my own data: live, read back."""
    c = args.cmd
    if c == "favorite-list-create":
        r = call(s, "POST", "/api/v3/favorite-lists", json={"name": args.name, "items": []})
        if r is not None: return done(f"created list {r['id']}", id=r["id"])
    elif c == "favorite-list-rename": call(s, "PATCH", f"/api/v3/favorite-lists/{args.id}", json={"name": args.name})
    elif c == "favorite-list-delete": call(s, "DELETE", f"/api/v3/favorite-lists/{args.id}")
    elif c == "favorite-list-add": call(s, "POST", f"/api/v3/favorite-lists/{args.id}/items", json={"items": [{"id": i, "is_favorited": True} for i in args.items]})
    elif c == "favorite-list-remove":
        call(s, "DELETE", f"/api/v3/favorite-lists/{args.id}/items/{args.item}")
    done(f"{c} {getattr(args, 'id', '')}: ok")
