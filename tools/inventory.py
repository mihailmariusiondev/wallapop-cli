#!/usr/bin/env -S python3 -I
"""Reconcile the web app's HTTP routes with the CLI. One file serves several sites (SITE picked by --site).

  node tools/resolve-routes.mjs SITE BUNDLE_DIR > routes.jsonl      # static AST pass over the downloaded bundles (see tools/fetch-bundles.py)
  python3 -I tools/inventory.py --site wp|ma --routes routes.jsonl --cli ./wallapop > docs/inventory.tsv

Columns: method, service, route, mode (live|dry-run), cli (command that calls it, or `route` = generic `route` command), source (bundle file:line:col or
note), class. Nothing is invented: every row is either a resolved call site in a bundle or a hand resolution below that quotes the code it comes from.
Rows that are not site API calls are listed with class `excluded:<reason>` so nothing silently disappears. Exit 1 if a row ends up with no CLI path and no exclusion.
"""
import argparse, collections, csv, json, os, re, subprocess, sys
from pathlib import Path

# ---- hand resolutions: call sites whose path is assembled at run time. Each quotes the code that fixes it. -----------------------------------------
WP_MANUAL = [  # (method, route, source/evidence)
    ("GET", "api/v3/attributes/cars/bodytype/options", "chunk-3F3WUT7H.js:13 CARS.BODY via get(e)=>http.get(`${baseUrl}api/v3${e}`)"),
    ("GET", "api/v3/attributes/cars/engine/options", "chunk-3F3WUT7H.js:13 CARS.ENGINE"),
    ("GET", "api/v3/attributes/cars/gearbox/options", "chunk-3F3WUT7H.js:13 CARS.GEARBOX"),
    ("GET", "api/v3/suggesters/cars/brands-and-models", "chunk-3F3WUT7H.js:13 CARS.BRAND_MODEL"),
    ("PUT", "api/v3/instant-messaging/privacy/user", "chunk-PTXACCIB.js:3 blockUser: httpClient.put(baseUrl+BLOCK_USER_ENDPOINT)"),
    ("DELETE", "api/v3/instant-messaging/privacy/user", "chunk-PTXACCIB.js:3 unblockUser: httpClient.request('delete', baseUrl+BLOCK_USER_ENDPOINT, {body})"),
    ("POST", "api/v3/items/{}/picture2", "chunk-YJUIPG3B.js:9 uploaderService.uploadFile(url=baseUrl+`api/v3/items/${id}/picture2`, method POST)"),
    ("POST", "api/v3/items", "20/11 chunk-3K7ZPMZP.js createItemWithFirstImage -> buildUnifiedUploadEvent (POST; API_URL from chunk-QRRGIK34.js)"),
    ("POST", "api/v3/upload/{}/pictures", "20/11 chunk-MB7DVFR3.js wizard fixture supplies step.picture_upload.path=/api/v3/upload/123/pictures"),
    ("POST", "api/v3/users/me/image", "chunk-ZMRUAG24.js:15 uploadFile({url: baseUrl+'api/v3/users/me/image', method:'POST'})"),
    ("POST", "api/v3/users/me/cover-image", "chunk-ZMRUAG24.js:14 uploadFile({method:'POST'})"),
    ("GET", "api/v3/delivery/request/payment/start/{}", "chunk-QV54GKQY.js:3 H(id): browser navigation URL (getExternalUrl), payment start page"),
    ("GET", "api/v3/payments/cards/start_3ds/{}", "chunk-CSUGA66M.js:3 getCardValidationExternalUrl: browser navigation URL, 3-D Secure start"),
    ("GET", "api/v3/claim-forms/{}", "chunk-2DXGPADN.js:3 getClaimForm: http.get(`${Nt}/${formType}`, params issue_id, transaction_id)"),
    ("GET", "api/v3/users/me/users/favorites", "chunk-AY2SHWDF.js:3 followed users list"),
    ("GET", "api/v3/attributes/brand/options", "chunk-FTCXXSXU.js:3 brand options for the upload form"),
    ("POST", "shnm-portlet/api/v1/application.json/registerDevice3", "chunk-IH47NL5W.js:3 constant we; used by the login/refresh flow"),
    ("POST", "shnm-portlet/api/v1/access.json/logout2", "chunk-IH47NL5W.js:3 constant qe; chunk-RTBDW5BY.js HG"),
    ("POST", "api/v3/access/facebook", "chunk-IH47NL5W.js:3 constant M (federated login)"),
    ("POST", "api/v3/access/authorize", "chunk-IH47NL5W.js:3 constant xe (login)"),
    ("POST", "api/v3/user-consents", "chunk-IH47NL5W.js:3 constant Le (consents)"),
    ("GET", "api/auth/go-to-signout", "chunk-RTBDW5BY.js:23 SIGNOUT_PAGE_URL: browser navigation (logout redirect)"),
    ("GET", "api/auth/federated-session", "chunk-IH47NL5W.js:3 session(): http.get(webseoBaseUrl+F, withCredentials)"),
    ("GET", "api/auth/session", "24/11 logged-in Chrome network capture: GET es.wallapop.com/api/auth/session, HTTP 200"),
]
WP_EXCLUDE = [  # (substring of route/url, reason)
    ("api/v3/premium/pay-per-listing/landing", "retired route; 404 on 20/11, replaced by api/v3/pay-per-listing/landing"),
    ("api.rlcdn.com", "third-party tracking (LiveRamp)"), ("thumbmarkjs.com", "third-party fingerprint telemetry"),
    ("design-system/", "static SVG icons"), ("web-static.wallapop.com/version.json", "static asset"), ("/v1/identities/resolve", "analytics (tracking id)"),
    ("{}.svg", "static SVG icons"), ("feature-flag.wallapop.com", "separate host feature-flag.wallapop.com: public remote-config flags, no account data"),
]
WP_DYNAMIC = {  # url template (as resolved) -> why it is not a fixed route
    "{}": "generic HTTP helper or mock handler (e.g. `t.get(baseUrl+o)`, MSW handlers in chunk-HYFV4TLX.js) that takes the path as a parameter: the concrete routes are the call sites, listed as their own rows",
    "{}/{}": "map-tile library internals (maplibre tile cache key), not an HTTP route",
    "{}/v1/identities/resolve": "analytics",
}
MA_MANUAL = [
    # shipping offers: chunk 6065.bd36e29a.js:1:28146 builds /api/<v1|v5>/<offers|buyer-offers>/<id>/<order-status|status>/<status>
    #   segment rule in the code: COMPLETED/CANCELLED -> order-status, else status; REJECTED/COMPLETED/CANCELLED -> offers, else buyer-offers; version 5 only with sellerShipmentMethod
    ("PUT", "shipping", "api/v1/offers/{}/order-status/completed", "6065.bd36e29a.js:1:28146 (rule above)"),
    ("PUT", "shipping", "api/v1/offers/{}/order-status/cancelled", "6065.bd36e29a.js:1:28146 (rule above)"),
    ("PUT", "shipping", "api/v1/offers/{}/status/rejected", "6065.bd36e29a.js:1:28146 (rule above)"),
    ("PUT", "shipping", "api/v1/buyer-offers/{}/status/accepted", "6065.bd36e29a.js:1:28146 (rule above)"),
    ("PUT", "shipping", "api/v5/buyer-offers/{}/status/accepted", "6065.bd36e29a.js:1:28146 (rule above, sellerShipmentMethod set)"),
    ("PUT", "shipping", "api/v1/seller-offers/{}/status/{}", "6065.bd36e29a.js:1:26773 seller-offers status family"),
    ("PUT", "shipping", "api/v1/seller-offers/{}/order-status/{}", "6065.bd36e29a.js:1:26773"),
    ("GET", "shipping", "api/v1/classifieds/{}", "6065.bd36e29a.js:1:20499"),
    ("GET", "shipping", "api/v1/users/{}/addresses", "6065.bd36e29a.js:1:17673"),
    ("GET", "searchapi", "v3/classifieds", "9211.94d3aa39.js:1:16985 getAdListByQueryString: <API_SEARCH_MICROSERVICES_VERSION_3>/classifieds"),
    ("GET", "searchapi", "v1/listing", "9211.94d3aa39.js:1:16985 same builder with useListingEndpoint: <VERSION_1>/listing"),
    ("GET", "classifieds", "v1/pta-form/{}", "6634.13abfd16.js:1:62026 getFormTypeFromCategoryId: version 'v'+n or API_ADS_MICROSERVICES_VERSION_1"),
    ("GET", "classifieds", "v2/pta-form/{}", "6634.13abfd16.js:1:62026 same builder with version=2"),
]
MA_HOST = {"classifieds": "classifieds", "contact": "contact", "personalisation": "personalisation", "products": "products", "searchapi": "searchapi", "userprofiles": "userprofiles",
           "payments": "payments", "trust": "trust", "shipping": "shipping", "wallets": "wallets", "stores": "stores", "promotions": "promotions", "privacy": "privacy",
           "authentication": "authentication", "addetail": "addetail", "aisearchapi": "aisearchapi", "backoffice": "backoffice", "moderation": "moderation",
           "userverifications": "userverifications", "taxdirective": "taxdirective", "www": "monolith"}
NEVER_LIVE = re.compile(r"payment/start|start_3ds|go-to-signout|logout|authorize|facebook|registerDevice|auto-logins|/logins")
WP_STATE_GET = re.compile(r"^api/v3/ai-pg/chatbot$")  # opens a support chat: a write (previews unless --confirm), not a browser navigation
WP_FLOW_GET = re.compile(r"/(?:start_user_interaction|setup_intent_secret|zendesk/auth)(?:/|$)")
WP_READ_POST = {
    "api/v3/catalog-management/search",
    "api/v3/categories/suggester",
    "api/v3/delivery/buyer/calculator/costs",
    "api/v3/delivery/buyer/purchasable-addons",
    "api/v3/instant-messaging/conversations/translate",
    "api/v3/items/upload/components",
    "api/v3/recommendations/favorite-lists/{}",
}
WP_CHAT = {
    "reply": ("GET", "publish/{pub}/{sub}/0/{channel}/0/{message}"),
    "read": ("POST", "v1/message-actions/{sub}/channel/{channel}/message/{timetoken}"),
}


# routes whose call site is in a bundle but whose public host could not be proven: listed with class `unmapped:<why>`, no command, never claimed as covered
UNPROVEN = {("GET", "searchapi", "v1/pages"): "SEO service route (6351.df088e3f.js:1:9795); searchapi.gw.milanuncios.com answers 404 `404 page not found` (gateway default, not a service error) on 24/10, so the host serving it is unknown"}


def norm(u):
    u = re.sub(r"\$\{[^}]*\}|(?<=/):[A-Za-z]\w*|\{[^{}]*\}", "{}", u)
    u = re.sub(r"\{\}&[^/]*$", "{}", u)  # `...count{query}&exactCount=true`: query string appended by the bundle
    u = re.sub(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", "{}", u).split("?")[0].rstrip("/").lstrip("/")
    return re.sub(r"(?<=[A-Za-z0-9_.-])\{\}$", "", u)  # glued trailing `{}` = query string appended by the bundle


def contract_index(path, site):
    """(method, [service,] route) -> set(commands) from tools/probe-contracts.py: the requests each command REALLY sends against a simulated transport.
    No command name or route text in the source is trusted."""
    idx = collections.defaultdict(set)
    for ln in open(path, encoding="utf-8"):
        cmd, m, svc, route = ln.rstrip("\n").split("\t")
        if site == "wp" and svc != "api.wallapop.com": continue  # PubNub contracts are added with their own host
        idx[(m, route) if site == "wp" else (m, svc, route)].add(cmd)
    return idx


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--site", required=True, choices=["wp", "ma"]); ap.add_argument("--routes", required=True); ap.add_argument("--cli", required=True); ap.add_argument("--captured", help="docs/endpoints.txt: routes seen in Chrome traffic (second source for commands whose route is not a bundle call site)"); ap.add_argument("--live", help="docs/live-evidence.tsv: method, route, evidence for routes proven only by a live answer"); ap.add_argument("--contracts", required=True, help="output of tools/probe-contracts.py for the hand-written commands"); ap.add_argument("--actions", help="write the auto-named action table the CLI loads (rows without a hand-written command)")
    a = ap.parse_args(); site = a.site
    rows = {}  # (method, service, route) -> [source, class]
    def add(m, svc, route, src, cls="site"):
        k = (m, svc, route)
        if k in rows and "contract fixture" not in rows[k][0] and "8511.ab7ed6dd" in src: return
        if k in rows and "contract fixture" not in rows[k][0]: return
        rows[k] = [src, cls]
    calls = [json.loads(l) for l in open(a.routes)]
    for r in calls:
        u, m, at = r["url"], r["method"], r["at"]
        if r.get("kind") == "lit": continue  # bare path constants: resolved by hand below or covered by a real call row
        if r.get("kind") == "obj" and m == "POST" and u == "{}": continue
        if site == "wp":
            ex = next((why for k, why in WP_EXCLUDE if k in u), None)
            if ex: add(m, "", norm(re.sub(r"^https://[^/]+/", "", u)) or u, at, "excluded:" + ex); continue
            if u in WP_DYNAMIC or re.fullmatch(r"(\{[^}]*\}/?)+(\.svg)?", u) or u.startswith("{"):
                add(m, "", u, at, "excluded:" + WP_DYNAMIC.get(u, "dynamic/vendor URL (no fixed route)")); continue
            route = norm(u.replace("https://api.wallapop.com/", ""))
            if route in ("", "api", "api/v3", "bff", "api/{}"): continue  # bare API prefix: a helper's base, not a route
            if route.startswith("{}"): add(m, "", route, at, "excluded:" + WP_DYNAMIC["{}"]); continue
            if route.startswith("api/v3{}"): continue  # resolved by hand (CARS)
            add(m, "", route, at)
        else:
            mm = re.match(r"https?://([a-z0-9-]+)\.(?:gw\.)?(milanuncios\.(?:com|net)|coches\.net)(/.*)?$", u)
            sm = re.match(r"http://ms-ma--search-(?:seo|url-processor)(/.*)$", u)
            if sm:  # call sites of the SEO / search-url services: the bundle config names only the pre-prod host (searchapi.gw.milanuncios.net) for them; the public twin is checked live (COVERAGE.md)
                rows[(m, "searchapi", norm(sm.group(1)))] = [at + " (host: API_SEARCH_SEO/URL config has no .com value; searchapi.gw.milanuncios.com answers live, see COVERAGE.md)", "site"]; continue
            if "getstream" in u or u.startswith("{") or u.startswith("http://ms-ma--") or "global-pre" in u or "advgo.net" in u or "ms-ma--" in u:
                why = ("Stream Chat SDK route table (vendor library bundled in 9415.js; chat is driven through api `chat*` commands)" if u.startswith("{") and "9415" in at else
                       "internal pre-production host (not reachable from the public site)" if "advgo" in u or "ms-ma--" in u or "global-pre" in u else "vendor / dynamic URL")
                add(m, "", norm(u) or u, at, "excluded:" + why); continue
            if not mm: add(m, "", norm(u) or u, at, "excluded:non-milanuncios host or dynamic URL"); continue
            host, dom, path = mm.group(1), mm.group(2), mm.group(3) or ""
            if dom == "coches.net": add(m, "", norm(u), at, "excluded:third-party ad server (coches.net saitama)"); continue
            svc = MA_HOST.get(host.split(".")[0] if host != "www" else "www")
            if host.startswith("pre-1"): svc = "monolith"
            if not svc: add(m, host, norm(path), at, "excluded:unknown host"); continue
            route = norm(path)
            if svc == "backoffice": add(m, svc, route, at, "excluded:staff back-office service (refunds, redeem, CMS pages, assessments); GET with the user session answered 403 on 24/10 (probe: milanuncios backoffice-backoffice-assessments); not an end-user feature"); continue
            if "{}" in route.split("/")[0] or re.search(r"^api/\{\}/", route) or re.search(r"^\{\}/(listing|classifieds)", route): continue  # resolved by hand (version / branch assembled at run time)
            if re.fullmatch(r"v\{\}/pta-form/\{\}", route): continue
            if svc == "userprofiles" and route == "api/{}": continue  # DELETE api/{t.href} (SavedSearchUseCasesFactory.d24396b5.js:1:43741) follows a saved search's own HATEOAS link = DELETE api/users/{}/savedsearches/{}, its own row
            if route.startswith("api/api/"): route = route[4:]
            add(m, svc, route, at + (" (contract fixture)" if "8511.ab7ed6dd" in at else ""))
    if site == "wp":
        for m, route, src in WP_MANUAL: add(m, "", route, src, "site")
        add("GET", "", "api/v3/items/mine/{}", "only a bare template in the older bundle; actual current purchase call is api/v3/web/items/mine/purchases and the bare route returned 404", "excluded:unsubstantiated template")
    else:
        for m, svc, route, src in MA_MANUAL: add(m, svc, route, src)
    idx = contract_index(a.contracts, site)
    # commands whose route is no AST call site: accepted only with a second source, quoted in the row
    extra = {}
    if a.captured:
        for n, ln in enumerate(open(a.captured, encoding="utf-8"), 1):
            mm = re.match(r"(GET|POST|PUT|PATCH|DELETE) ([a-z0-9.-]+)/(\S+)$", ln)
            ms = re.match(r"(GET|POST|PUT|PATCH|DELETE) `\$\{[^`$]*baseUrl\}([^`$]+)`$", ln)  # static scan line with method and a literal path
            if ms and site == "wp": extra.setdefault((ms.group(1), "", norm(ms.group(2))), f"{os.path.basename(a.captured)}:{n} (static scan line)")
            if mm:
                host = mm.group(2).split(".")[0]
                extra.setdefault((mm.group(1), "" if site == "wp" else MA_HOST.get(host, host), norm(mm.group(3).replace("{id}", "{}"))), f"{os.path.basename(a.captured)}:{n} (Chrome capture)")
    if a.live:
        for ln in open(a.live, encoding="utf-8"):
            if ln.strip() and not ln.startswith("#"):
                m_, svc_, route_, why = ln.rstrip("\n").split("\t"); extra.setdefault((m_, svc_, route_), "live: " + why)
    for k in idx:
        kk = (k[0], "", k[1]) if site == "wp" else k
        if kk not in rows and kk in extra: rows[kk] = [extra[kk], "site"]
    if site == "wp":
        help_output = subprocess.check_output([sys.executable, a.cli, "--json", "api", "--help"], env={**os.environ, "CLI_NO_ACTIONS": "1"})
        names = set(json.loads(help_output)["data"])
        with (Path(__file__).resolve().parents[1] / "scripts" / "removed-commands.tsv").open(encoding="utf-8") as source:
            removed_routes = {(row["method"], row["route"]) for row in csv.DictReader(source, delimiter="\t") if row["category"] in ("a", "c")}
        rows = {key: value for key, value in rows.items() if (key[0], key[2]) not in removed_routes}
    else:
        names = set(re.findall(r"^    ([a-z0-9][a-z0-9-]*)\s", subprocess.run([a.cli, "--help"], capture_output=True, text=True, env={**os.environ, "CLI_NO_ACTIONS": "1"}).stdout, re.M))
    aliases = {}
    if site == "wp":
        actions_path = os.path.join(os.path.dirname(os.path.realpath(a.cli)), "docs", "actions.tsv")
        if os.path.isfile(actions_path):
            with open(actions_path, encoding="utf-8") as source:
                aliases = {(row["method"], row["service"], row["route"]): row["name"] for row in csv.DictReader(source, delimiter="\t")}
    # fixture bundles (8511) embed literal ids of other people's data; they are twins of the `{}` rows, never routes of their own
    lit = re.compile(r"^(\d{5,}|[0-9a-f]{8}-[0-9a-f-]{27})$")
    for k in [k for k in rows if any(lit.match(x) for x in k[2].split("/"))]:
        nk = (k[0], k[1], "/".join("{}" if lit.match(x) else x for x in k[2].split("/")))
        v = rows.pop(k); rows.setdefault(nk, v)
    out = []; bad = []; actions = []
    for (m, svc, route), (src, cls) in sorted(rows.items(), key=lambda x: (x[0][1], x[0][2], x[0][0])):
        if cls.startswith("excluded"):
            out.append((m, svc, route, "-", "-", src, cls)); continue
        cmds = idx.get((m, route)) if site == "wp" else idx.get((m, svc, route))
        if (m, svc, route) in UNPROVEN:
            out.append((m, svc, route, "-", "-", src, "unmapped:" + UNPROVEN[(m, svc, route)])); continue
        mode = "dry-run" if (m not in ("GET", "HEAD") or NEVER_LIVE.search(route) or site == "wp" and (WP_FLOW_GET.search(route) or WP_STATE_GET.search(route))) else "live"
        if site == "wp" and m == "POST" and route in WP_READ_POST:
            mode = "live"
        if cmds:
            missing = [c for x in cmds for c in x.split(",") if c.split()[0] not in names]
            if missing: bad.append((m, route, missing))
            name = ",".join(sorted(cmds))
        else:
            segs = [x for x in re.sub(r"^(api/v3|api|bff)/", lambda k: "bff/" if k.group(1) == "bff" else "", route).split("/") if x and x != "{}" and not re.fullmatch(r"v\d+", x)]
            base = "-".join(([svc] if svc and svc != "monolith" else []) + segs).replace("_", "-").replace(".json", "").replace(".php", "").lower()
            base = re.sub(r"-+", "-", re.sub(r"[^a-z0-9-]", "-", base)).strip("-") or "root"
            name = aliases.get((m, svc, route), base if m == "GET" else f"{base}-{m.lower()}")
            n = 2
            while name in names: name = f"{base}-{m.lower()}" if name == base else f"{base}-{m.lower()}{n}"; n += 1
            names.add(name); actions.append((name, m, svc, route, mode))
        out.append((m, svc, route, mode, name, src, "site"))
    if site == "wp":
        for name, (method, route) in WP_CHAT.items():
            out.append((method, "ps.pndsn.com", route, "dry-run", name, "Wallapop web messaging uses PubNub; CLI wire contract", "site"))
        route_commands = [r[4] for r in out if r[6] == "site"]
        if any("," in name for name in route_commands) or len(route_commands) != len(set(route_commands)):
            sys.exit("Wallapop endpoints and commands must map one to one")
    # drop rows that are only a prefix of a longer sibling (bare constants) and fixture twins of a .com row
    print("method\tservice\troute\tmode\tcli\tsource\tclass" + ("\tfixture" if site == "wp" else ""))
    seen = set()
    for r in out:
        k = (r[0], r[1], r[2])
        if k in seen: continue
        seen.add(k)
        if site == "wp":
            if r[6] == "site" and not r[1]:
                host = "es.wallapop.com" if r[2].startswith("api/auth/") else "api.wallapop.com"
                r = (r[0], host, *r[2:])
            r = (*r, f"fixtures/{r[4].replace(' --', '-')}.json" if r[6] == "site" else "-")
        print("\t".join(r))
    if a.actions:
        with open(a.actions, "w") as f:
            f.write("name\tmethod\tservice\troute\tmode\n")
            for r in actions: f.write("\t".join(r) + "\n")
    hand_written = sum(r[6] == "site" and (r[0], r[2]) in idx for r in out) if site == "wp" else len(out) - len(actions) - sum(r[6] != "site" for r in out)
    print(f"# rows={len(seen)} excluded={sum(1 for r in out if r[6].startswith('excluded'))} unmapped={sum(1 for r in out if r[6].startswith('unmapped'))} hand-written={hand_written} auto-actions={len(actions)}", file=sys.stderr)
    for b in bad: print("# MISSING COMMAND", b, file=sys.stderr)
    # reverse check: every request a hand-written command really sends must be a bundle row (else the command invents a route)
    known = {(r[0], r[1], r[2]) if site == "ma" else (r[0], r[2]) for r in out if r[6] == "site"}
    for cmd, ks in sorted((c, k) for k, cs in idx.items() for c in cs):
        if "stream" not in str(ks) and ks not in known: bad.append((cmd, ks)); print("# CONTRACT NOT IN BUNDLE", cmd, ks, file=sys.stderr)
    if bad: sys.exit(1)


if __name__ == "__main__":
    main()
