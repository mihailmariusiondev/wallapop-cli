"""doctor, drift and selftest."""
import argparse
import io
import json
import os
import time
from contextlib import redirect_stdout
from datetime import datetime

import requests

from .base import ACTIONS, API, CONFIG_FILE, COOKIE_FILE, DOCS, DRIFT_WARNINGS, EXITS, INVENTORY, LOCAL_COMMANDS, LOGIN_STEP, NEXT_STEP, PROFILE, SESSION_COOKIE, SLUG, STATE, UA, VERSION, CliError, emit, out, redact, run
from .session import FixtureSession, LazySession, app_version, blocked, call, chrome_session, cookie_jar, exchange, halt_until, pace, web_session


def selftest(_, args):
    if args.live:
        run.min_gap = max(10, run.min_gap)
    from .cli import p  # the parser imports this module
    report = []
    commands = [
        ("doctor", ["doctor"]), ("me", ["me"]), ("wallet", ["wallet"]),
        ("search", ["search", "lámpara", "-n", "1"]),
        ("item", ["item", "{item}"]), ("seller", ["seller", "{seller}", "-n", "1"]),
        ("categories", ["categories"]), ("favorites", ["favorites", "-n", "1"]),
        ("saved-searches", ["saved-searches"]), ("inbox", ["inbox", "-n", "1"]),
        ("chat", ["chat", "{chat}", "-n", "1"]), ("unread", ["unread"]),
        ("listings", ["listings", "-n", "1"]), ("listings --sold", ["listings", "--sold", "-n", "1"]),
        ("listing show", ["listing", "show", "{listing}"]), ("listing buyers", ["listing", "buyers", "{listing}"]),
        ("sales-ongoing", ["sales-ongoing"]), ("deliveries", ["deliveries"]),
        ("deliveries --buyer", ["deliveries", "--buyer"]), ("delivery", ["delivery", "{delivery}"]),
        ("reviews", ["reviews"]), ("pending-reviews", ["pending-reviews"]), ("drift", ["drift"]),
    ]
    discovered = {}
    session = LazySession() if args.live else FixtureSession()
    for name, argv in commands:
        status, reason = "ok", "live read" if args.live else "recorded response"
        if name in ("doctor", "drift"):
            reason = "local diagnostics"
        try:
            if any(a.startswith("{") and a[1:-1] not in discovered for a in argv):
                key = next(a[1:-1] for a in argv if a.startswith("{"))
                status, reason = ("n.a.", discovered[key + "_empty"]) if key + "_empty" in discovered else ("fail", f"{key} discovery did not succeed")
            else:
                parsed = p.parse_args(["--json", *(discovered.get(a[1:-1], a) for a in argv)])
                # Child output is captured to obtain IDs without including any account data in the report.
                outer_json = run.json
                run.command = name
                try:
                    run.json = True
                    with redirect_stdout(io.StringIO()) as captured:
                        parsed.fn(session, parsed)
                finally:
                    run.json = outer_json
                    DRIFT_WARNINGS.clear()
                data = json.loads(captured.getvalue())["data"]
                if name == "drift" and data["drift"]:
                    status, reason = "fail", "the inventory differs; run wallapop --json drift"
                if name in ("search", "inbox", "listings", "deliveries"):
                    fields, rows = {
                        "search": ({"item": "id", "seller": "seller_id"}, data),
                        "inbox": ({"chat": "id"}, data["chats"] if name == "inbox" else data),
                        "listings": ({"listing": "id"}, data),
                        "deliveries": ({"delivery": "request_id"}, data),
                    }[name]
                    for key, field in fields.items():
                        if rows:
                            discovered[key] = rows[0][field]
                        else:
                            discovered[key + "_empty"] = f"{name} returned no matching records"
        except CliError as e:
            status, reason = "fail", e.outcome or SLUG.get(e.code, "error")
            if e.outcome == "drift":
                reason += ": " + str(e)
            if e.code == 5:
                reason += ": " + (e.hint or NEXT_STEP[5])
        except (KeyError, TypeError, ValueError, requests.RequestException) as e:
            status, reason = "fail", type(e).__name__
        report.append({"command": name, "status": status, "reason": reason})
        if status == "fail" and reason.startswith("halted"):
            report.extend({"command": other, "status": "fail", "reason": "Wallapop cooldown"} for other, _ in commands[len(report):])
            break
    code = int(any(row["status"] == "fail" for row in report))
    if run.json:
        emit(ok=not code, outcome="ok" if not code else "local_error", exit_code=code, data=report,
             error={"code": "local_error", "message": "one or more checks failed", "retryable": False,
                    "write_happened": False, "next_step": "see the failing row in data"} if code else None)
    else:
        print(f"{'Command':<22} {'Status':<6} Reason")
        for row in report:
            print(f"{row['command']:<22} {row['status']:<6} {row['reason']}")
    return code


def doctor(s, args):
    """Local files only: never calls Wallapop and never tries to log in."""
    src = "config" if os.path.exists(COOKIE_FILE) else "chrome-session"
    mark = {"found": False, "expires": None}  # key names avoid the redaction pattern (cookie/session/token)
    try:
        for c in cookie_jar()[1]:
            if c.name == SESSION_COOKIE: mark = {"found": True, "expires": c.expires and datetime.fromtimestamp(c.expires).isoformat(timespec="minutes"), "expired": c.is_expired()}
        state = "expired" if not mark["found"] or mark["expired"] else "present"  # absent or past expiry: both need a new login; the server's verdict is not checked offline
        reason = "no Wallapop session cookie in the source" if not mark["found"] else "session cookie is past its expiry" if mark["expired"] else "cookie not expired; Wallapop's verdict needs a live call (`wallapop --json me`)"
    except Exception as e:  # noqa: BLE001 -- the failure is the row of that task in the report
        state, reason = "unreadable", f"could not read the cookie source ({type(e).__name__})"
    until = halt_until()
    try: seen = json.load(open(os.path.join(STATE, "version.json")))
    except (OSError, ValueError): seen = None
    cookies_db = next((q for q in (os.path.join(PROFILE, "Default", "Network", "Cookies"), os.path.join(PROFILE, "Default", "Cookies")) if os.path.exists(q)), None)
    data = {"version": VERSION, "gate": "every non-GET previews offline unless --confirm",
            "config": {"file": CONFIG_FILE, "exists": os.path.isfile(CONFIG_FILE)}, "auth_source": src if mark["found"] else "none", "credential_names": [SESSION_COOKIE, "WALLAPOP_COOKIE_FILE", "WALLAPOP_CHROME_PROFILE"],
            "exit_codes": EXITS, "web_version_seen": seen,
            "source": {"category": src, "export_file": COOKIE_FILE, "export_file_exists": src == "config", "chrome_profile": PROFILE, "chrome_profile_exists": os.path.isdir(PROFILE), "chrome_db": cookies_db},
            "login": {"state": state, "reason": reason, "marker": mark},
            "paths": {"state_dir": STATE, "docs": DOCS},
            "halt": {"active": time.time() < until, "until": datetime.fromtimestamp(until).isoformat(timespec="seconds") if until else None},
            "generated_actions": len(ACTIONS)}
    if state != "present": data["next_step"] = LOGIN_STEP
    if args.live: data["api"] = live_session_check()
    out(data, [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in redact(data).items()])


def live_session_check():
    """doctor --live: one GET (the website's session endpoint with the saved cookies), no redirects. Only a refused session is renewed from Chrome (a login) and read once more."""
    def read():
        r = call(web_session()[0], "GET", "/api/auth/session", raw=True)  # 401 -> exit 3, 403/429/challenge -> 5, other non-2xx -> 4
        try: body = r.json()
        except ValueError: raise CliError("session endpoint answered without JSON", 4, r.status_code) from None
        if not (isinstance(body, dict) and "user" in body):  # next-auth answers {} when logged out
            raise CliError("Wallapop does not accept the session cookie", 3, r.status_code, LOGIN_STEP)
        return {"state": "accepted", "http": r.status_code, "expires": body.get("expires")}
    try: return read()
    except CliError as e:
        if e.code != 3 or not (jar := chrome_session()): raise
        exchange(jar=jar)
        return read()


def shape(v, depth=3, at=""):
    """Key paths of a JSON value down to `depth` levels; list items are merged under `[]`."""
    if depth == 0: return set()
    if isinstance(v, list): return set().union(*(shape(x, depth, at + "[]") for x in v)) if v else {at + "[]"}
    if isinstance(v, dict): return set().union(*({at + "." + k} | shape(x, depth - 1, at + "." + k) for k, x in v.items()))
    return set()


def drift(s, args):
    """Offline: the inventory (docs/inventory.tsv) against this parser (every mapped command exists, every command is mapped).
    --live: web version and bundle id (version.json) vs the last one seen, plus the shape of one public read vs its saved
    fixture (two GETs, no login). A changed site is drift:true, never an upstream error."""
    if not args.live:
        from .cli import p
        mapped = {name.split()[0] for r in INVENTORY for name in r[4].split(",") if name not in ("", "-")}
        if not INVENTORY: raise CliError("docs/inventory.tsv has no site rows: nothing to check", 1)
        commands = set(next(a for a in p._actions if isinstance(a, argparse._SubParsersAction)).choices) - LOCAL_COMMANDS
        data = {"live": False, "routes": len(INVENTORY),
                "inventory_commands_missing": sorted(mapped - commands), "commands_not_in_inventory": sorted(commands - mapped)}
        data["drift"] = bool(data["inventory_commands_missing"] or data["commands_not_in_inventory"])
        return out(data, [f"{len(INVENTORY)} routes checked against {len(commands)} commands: " + ("DRIFT, update the inventory (COVERAGE.md)" if data["drift"] else "consistent") + "; `drift --live` compares with the site"])
    try: before = json.load(open(os.path.join(STATE, "version.json")))
    except (OSError, ValueError): before = None
    try: now = app_version()
    except CliError as e:
        if e.http != 200: raise
        return out({"live": True, "previous": before, "drift": True, "reason": "version.json answered 200 without a version"}, ["DRIFT: version.json answered 200 without a version"])
    with pace():
        r = requests.get(API + "/api/v3/categories", headers={"User-Agent": UA, "X-AppVersion": now["app_version"]}, timeout=20, allow_redirects=False)
        blocked(r, "GET /api/v3/categories")
    if r.status_code != 200: raise CliError(f"GET /api/v3/categories: HTTP {r.status_code}", 4, r.status_code)
    fixture = json.load(open(os.path.join(DOCS, "fixtures", "categories.json")))["body"]
    try: body = r.json()
    except ValueError: body = None  # not JSON any more: every saved key counts as missing
    live, saved = shape(body), {k for k in shape(fixture) if "[REDACTED" not in k}  # keys masked at capture cannot be compared; new_keys may list their live names
    data = {"live": True, "version": now, "previous": before,
            "version_changed": bool(before) and before.get("version") != now["version"], "bundle_changed": bool(before) and before.get("app_id") != now["app_id"],
            "read": {"command": "categories", "fixture": "docs/fixtures/categories.json", "missing_keys": sorted(saved - live), "new_keys": sorted(live - saved)}}
    data["drift"] = data["version_changed"] or data["bundle_changed"] or bool(data["read"]["missing_keys"])
    out(data, [f"web {now['version']} (X-AppVersion {now['app_version']}, bundle {now['app_id']})" + (f", was {before['version']} / {before.get('app_id')}" if data["version_changed"] or data["bundle_changed"] else ", unchanged" if before else ", first record"),
               f"categories shape: {len(data['read']['missing_keys'])} keys missing, {len(data['read']['new_keys'])} new vs fixture"])
