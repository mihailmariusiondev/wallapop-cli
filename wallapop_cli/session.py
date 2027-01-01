"""The Wallapop session and its one way out: cookies, login, pacing, cool-down, the call itself, drift and recorded reads."""
import base64
import fcntl
import io
import json
import mimetypes
import os
import random
import re
import sys
import time
import urllib.parse
import warnings
from contextlib import contextmanager, nullcontext
from datetime import datetime
from functools import cache
from http.cookiejar import MozillaCookieJar

import requests
from cli_session import chrome_cookies, jar_from_entries, require_installed
from cli_session.pacing import Count, retry_after_seconds

from .base import (
    API,
    COOKIE_FILE,
    DOCS,
    DRIFT_WARNINGS,
    FLOW_GET,
    LOGIN_STEP,
    PREVIEWS,
    PROFILE,
    SESSION_COOKIE,
    STAGES,
    STATE,
    STATE_GET,
    UA,
    UPLOAD_V2,
    VERSION_URL,
    WEB,
    CliError,
    browser_only,
    done,
    max_requests,
    note,
    out,
    redact,
    redact_body,
    redact_text,
    run,
)

# --- auth -----------------------------------------------------------------------------------------

def cookie_jar():
    """(source category, Wallapop cookies incl. expired). Order: Netscape export file (WALLAPOP_COOKIE_FILE), then the Chrome profile."""
    if os.path.exists(COOKIE_FILE):
        jar = MozillaCookieJar(COOKIE_FILE)
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="http.cookiejar bug!", category=UserWarning)
            jar.load(ignore_discard=True)
        src = "config"
    else:
        jar, src = chrome_jar(), "chrome-session"
    return src, [c for c in jar if c.domain.lstrip(".") in ("wallapop.com", "es.wallapop.com")]


def chrome_jar():
    """The user's Chrome profile cookies of Wallapop, read from its files on disk: no browser is started and no debugging port is used. Empty when the profile cannot be read."""
    return jar_from_entries(chrome_cookies(PROFILE, "wallapop.com"))


def write_jar(jar):
    os.makedirs(os.path.dirname(COOKIE_FILE), mode=0o700, exist_ok=True)
    tmp = COOKIE_FILE + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600); os.close(fd)
    jar.save(tmp, ignore_discard=True, ignore_expires=True); os.replace(tmp, COOKIE_FILE)


def chrome_session():
    """The user's Chrome Wallapop cookies as a jar for COOKIE_FILE, or None: only when the profile holds a live session cookie different from the one in use (the same one cannot help)."""
    fresh = [c for c in chrome_jar() if c.domain.lstrip(".") in ("wallapop.com", "es.wallapop.com")]
    try: used = cookie_source()[1].get(SESSION_COOKIE)
    except Exception: used = None  # noqa: BLE001, S110 -- an unreadable source: any live cookie of Chrome's is news
    if not any(c.name == SESSION_COOKIE and not c.is_expired() and c.value != used for c in fresh): return None
    jar = MozillaCookieJar(COOKIE_FILE)
    for c in fresh: jar.set_cookie(c)
    return jar


def check_account(s, renewed):
    """A renewal never switches accounts: the account id inside the new bearer (`sub`) must be the one kept next to the cookie file by earlier logins.
    Without a cookie file or that id there is no account on record: the first one is accepted."""
    who, known, record = bearer_claims(s).get("sub"), None, COOKIE_FILE + ".account"
    try:
        if os.path.exists(COOKIE_FILE):
            with open(record) as f: known = f.read()
    except FileNotFoundError: pass
    except OSError: known = ""  # there is a record and nobody can read it: no renewal can be shown to match
    if renewed and known is not None and who != known:
        raise CliError("the saved Wallapop session ended, and the user's Chrome is not shown to be signed in to the same account", 3,
                       hint=f"sign in to the saved account in the user's Chrome, then retry; to switch accounts on purpose delete {COOKIE_FILE}")
    if who and who != known:
        try:
            os.makedirs(os.path.dirname(record), mode=0o700, exist_ok=True)
            with open(record + ".tmp", "w") as f: f.write(who)
            os.replace(record + ".tmp", record)
        except OSError as e:  # the login itself works; the next one tries again
            note(f"could not save the account id ({type(e).__name__}): {record}")


def cookie_source():
    """(source category, live cookie dict)."""
    src, jar = cookie_jar()
    return src, {c.name: c.value for c in jar if not c.is_expired()}


def web_session(source=None):
    try:
        _, ck = cookie_source() if source is None else source
    except Exception:  # noqa: BLE001 -- whatever the store raises, it is one stop with its own message
        raise CliError("could not read the Wallapop cookie source", 3, hint="check WALLAPOP_COOKIE_FILE or WALLAPOP_CHROME_PROFILE") from None
    if SESSION_COOKIE not in ck:
        raise CliError("no Wallapop session cookie", 3, hint=LOGIN_STEP)
    s = requests.Session(); s.headers["User-Agent"] = UA
    for k, v in ck.items():
        if k != "accessToken": s.cookies.set(k, v, domain=".wallapop.com")  # stale bearer would be served back
    return s, ck


def login(source=None):
    """A session that is missing or refused is re-read once from the user's Chrome profile files before giving up (exit 3)."""
    try:
        return exchange(source)
    except CliError as e:
        if e.code != 3 or source is not None or not (jar := chrome_session()): raise
        return exchange(jar=jar)


def exchange(source=None, jar=None):
    """Federated session exchanges the Chrome session for a short-lived API bearer. `jar`: newer cookies to try; they are saved only once they prove to be the same account's."""
    s, ck = web_session(source if jar is None else ("chrome-session", {c.name: c.value for c in jar if not c.is_expired()}))
    app = app_version(86400)
    with pace():
        r = s.get(WEB + "/api/auth/federated-session", timeout=20, allow_redirects=False)
        blocked(r, "federated-session")
    token = next((c.value for c in s.cookies if c.name == "accessToken"), None)
    if r.status_code == 401 or (200 <= r.status_code < 300 and not token):
        raise CliError("session expired", 3, r.status_code, LOGIN_STEP)
    if not 200 <= r.status_code < 300:
        raise CliError("Wallapop session endpoint unavailable", 4, r.status_code)
    cookies = list(s.cookies)
    s.cookies.clear()
    s.headers.update({"Authorization": f"Bearer {token}", "X-DeviceID": ck.get("device_id", ""), "X-DeviceOS": "0", "DeviceOS": "0", "X-AppVersion": app["app_version"]})
    check_account(s, renewed=jar is not None)
    if jar is not None:
        try: write_jar(jar)
        except OSError as e: note(f"could not save the renewed session ({type(e).__name__}): {COOKIE_FILE}")
    save_session(cookies, ck)
    return s


def save_session(cookies, ck):
    """The session endpoint hands back a fresh 30-day session cookie on every call. Keep it in COOKIE_FILE (first run: copied from Chrome), so the session renews by use and Chrome is only the one-time bootstrap."""
    new = next((c for c in cookies if c.name == SESSION_COOKIE and c.value != ck[SESSION_COOKIE]), None)
    if not new: return
    try:
        jar = MozillaCookieJar(COOKIE_FILE)
        if os.path.exists(COOKIE_FILE):
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", message="http.cookiejar bug!", category=UserWarning)
                jar.load(ignore_discard=True)
        else:
            for c in cookie_jar()[1]: jar.set_cookie(c)
        jar.set_cookie(new)
        write_jar(jar)
    except Exception as e:  # noqa: BLE001 -- the command itself works; only the renewal is lost
        note(f"could not save the renewed session ({type(e).__name__}): {COOKIE_FILE}")


def app_version(max_age=0):
    """Live web version (version.json, unauthenticated, paced). X-AppVersion is it without dots (8.3288.0 -> 832880), as the web bundle builds it. Recorded for doctor/drift."""
    saved = os.path.join(STATE, "version.json")
    if max_age and os.path.exists(saved) and time.time() - os.path.getmtime(saved) < max_age:
        try:
            with open(saved) as f: seen = json.load(f)
            if seen["app_version"]: return seen
        except (ValueError, KeyError, TypeError): pass  # unreadable: ask again
    with pace():
        try: r = requests.get(VERSION_URL, headers={"User-Agent": UA}, timeout=20, allow_redirects=False)
        except requests.RequestException as e: raise CliError(f"version.json: network error ({type(e).__name__})", 4) from None
        blocked(r, "version.json")
    try: v = r.json(); version, app_id = str(v["version"]), v.get("appId")
    except (ValueError, KeyError, TypeError): raise CliError(f"version.json: HTTP {r.status_code}, no version", 4, r.status_code) from None
    seen = {"version": version, "app_id": app_id, "app_version": version.replace(".", ""), "seen_at": datetime.now().isoformat(timespec="seconds")}
    with open(os.path.join(STATE, "version.json"), "w") as f: json.dump(seen, f)
    return seen


# --- http / output --------------------------------------------------------------------------------

def bearer_claims(session):
    """What the bearer returned by Wallapop says about itself ({} when it is no JWT)."""
    token = session.headers.get("Authorization", "").removeprefix("Bearer ").split(".")
    if len(token) != 3:
        return {}
    try:
        payload = json.loads(base64.urlsafe_b64decode(token[1] + "=" * (-len(token[1]) % 4)))
        return payload if isinstance(payload, dict) else {}
    except ValueError:
        return {}


def bearer_expiry(session):
    expires = bearer_claims(session).get("exp")
    return expires if type(expires) is int else None


class LazySession:
    """Logs in on the first real request, so previews and offline commands never touch the network."""
    s = None
    expires = None

    def session(self):
        if self.s is None or (self.expires is not None and self.expires <= time.time() + run.min_gap + 20):
            self.s = login()
            self.expires = bearer_expiry(self.s)
        return self.s


def halt_until():
    path = os.path.join(STATE, "halt")
    try:
        with open(path) as f: return float(f.read())
    except FileNotFoundError: return 0
    except (OSError, ValueError) as e:
        print(f"cool-down file unreadable ({type(e).__name__}), no cool-down read from it: {path}", file=sys.stderr)
        return 0


@contextmanager
def pace():
    """Space requests from the end of the preceding call, across processes. Every live request runs inside it, so it also refuses outside a mise install and
    adds itself to the account's shared count (waiting there when a cap is set and full)."""
    require_installed()
    os.makedirs(STATE, exist_ok=True)
    clock = os.path.join(STATE, "clock")
    with open(clock, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        if time.time() < (until := halt_until()):
            raise CliError(f"halted: Wallapop asked to back off for another {int(until - time.time())} s", 5, None, f"wait until {datetime.fromtimestamp(until):%Y-%m-%d %H:%M:%S}; writes are never retried")
        wait = os.fstat(f.fileno()).st_mtime + random.uniform(run.min_gap, run.min_gap + 1) - time.time()
        if wait > 0:
            time.sleep(wait)
        try: Count("wallapop").take()
        except OSError as e: raise CliError(f"nothing was sent: the shared request count cannot be used ({e})", 1) from None
        try:
            yield
        finally:
            os.utime(clock)


def blocked(r, what):
    """403, 429 or a Cloudflare challenge (any status): store the cool-down and halt. Call it inside `with pace()`."""
    if r.status_code in (403, 429) or r.headers.get("cf-mitigated") == "challenge": halt(r, what)


def is_page(r):
    """A block or maintenance page; plain text is a real answer."""
    return bool(r.text.strip() and ("html" in r.headers.get("content-type", "") or re.match(r"\s*<(!doctype )?html", r.text, re.I)))


def is_refusal(r):
    """The API's own 403, about one action: a JSON object that sends to no captcha, or nothing at all. Any other text ("error code: 1020") is a block."""
    try: return not r.text.strip() or isinstance(json.loads(r.text), dict) and "captcha" not in r.text.lower()
    except ValueError: return False


def halt(r, what):
    """Keep Retry-After (seconds or HTTP date; else a minute for the API's own 403, an ordinary refusal, and an hour for a block, as cli-session) as a cool-down for later processes (no 1 h cap). Nothing is retried."""
    ra = r.headers.get("Retry-After", "")
    challenge = r.headers.get("cf-mitigated") == "challenge"
    secs = retry_after_seconds(ra, 60 if r.status_code == 403 and not challenge and is_refusal(r) else 3600)
    secs = min(max(secs, 60), 30 * 86400)  # a minute at least, even when the site says 0; the top only keeps the timestamp representable; the message shows the raw header next to the applied wait
    halt_file = os.path.join(STATE, "halt")
    with open(halt_file + ".tmp", "w") as f: f.write(str(time.time() + secs))
    os.replace(halt_file + ".tmp", halt_file)  # never half a cool-down
    kind = "browser challenge" if challenge else f"HTTP {r.status_code}"
    raise CliError(f"{what}: {kind}; halted for {int(secs)} s (Retry-After {ra or 'absent, default used'})", 5, r.status_code,
                   f"wait until {datetime.fromtimestamp(time.time() + secs):%Y-%m-%d %H:%M:%S}; check wallapop --json doctor")


ERROR_HEADERS = re.compile(r"^(content-type|content-length|retry-after|www-authenticate|server|cf-ray|x-[\w-]*(error|request|correlation|trace)[\w-]*)$", re.I)


def http_detail(r):
    """`HTTP 400` plus Wallapop's redacted answer; an empty body says so and lists the response headers that can explain it (an allow-list: Set-Cookie never prints)."""
    body = redact_body(r.text, 500).strip()
    if body: return f"HTTP {r.status_code} {body}"
    headers = ", ".join(f"{k}: {redact_text(v)[:80]}" for k, v in r.headers.items() if ERROR_HEADERS.match(k))
    return f"HTTP {r.status_code} with an empty body (response headers: {headers or 'none relevant'})"


def says_error(r):
    """A 2xx whose JSON carries an error proves nothing about the write."""
    try: body = r.json() if r.content else None
    except ValueError: return False
    return isinstance(body, dict) and bool(body.get("error") or body.get("errors"))


def call(s, method, path, read=False, raw=False, **kw):
    """One API call. Every non-GET (read=False) only previews offline unless --confirm. Never retried. Non-2xx -> CliError."""
    write = method not in ("GET", "HEAD") and not read or method == "GET" and bool(STATE_GET.search(path.split("?")[0]))
    flow = method in ("GET", "HEAD") and FLOW_GET.search(urllib.parse.unquote(path.split("?")[0]))
    if flow: browser_only()
    base = WEB if path.startswith("/api/auth/") else API
    if flow or (write and not run.confirm):
        preview(method, base + path, **kw)
        return None
    if isinstance(s, LazySession): s = s.session()  # log in before taking the clock: login paces its own requests
    what = f"{method} {path.split('?')[0]}"
    with (nullcontext() if isinstance(s, FixtureSession) else pace()):
        if write: STAGES.append(stage := {"request": what, "landed": None})
        try:
            r = s.request(method, base + path, timeout=60, allow_redirects=False, **kw)
        except requests.RequestException as e:
            raise CliError(f"{what}: network error ({type(e).__name__})" + ("; the write may have landed" if write else ""), 4) from None
        challenge = r.headers.get("cf-mitigated") == "challenge"
        html = write and is_page(r)
        page = 200 <= r.status_code < 300 and html
        error = write and 200 <= r.status_code < 300 and says_error(r)
        if write and 200 <= r.status_code < 300 and not (page or error or challenge): stage["landed"] = True
        elif write and 400 <= r.status_code < 500 and r.status_code not in (403, 408, 429) and not challenge: stage["landed"] = False  # rejected: nothing changed; a 403 or 429 may still have been processed
        if (write and r.status_code == 403 and not (challenge or html)
                and path.startswith("/api/v3/items/") and path.endswith(("/activate", "/inactivate"))):
            what += ": not available for this account or listing"; stage["landed"] = False  # the site's known refusal
        blocked(r, what)
    if not 200 <= r.status_code < 300:
        raise CliError(f"{what}: {http_detail(r)}", 3 if r.status_code == 401 else 4, r.status_code)
    run.more = r.headers.get("x-nextpage") or ""
    if page: raise CliError(f"{what}: HTTP {r.status_code} with a page instead of the API's answer", 4, r.status_code)
    if error: raise CliError(f"{what}: {http_detail(r)}", 4, r.status_code)
    schema = None if write else response_schema(method, path)
    if raw and not schema:
        return r
    plain = False
    try:
        body = r.json() if r.content else {}
    except ValueError:
        if schema and "string" not in schema.get("type", []):
            raise drift_error(method, "$", "expected JSON") from None
        body, plain = r.text, True
    if schema:
        for field, detail, optional in schema_errors(schema, body):
            error = drift_error(method, field, detail)
            if run.strict_drift or not optional:
                raise error
            if not detail.startswith("optional field"):  # absent or empty is normal; only a wrong type warns by default
                DRIFT_WARNINGS.append(str(error))
    if raw:
        return r
    return {"_text": redact_body(body, 500)} if plain else body


@cache
def response_schemas():
    with open(os.path.join(DOCS, "response-schemas.json"), encoding="utf-8") as f:
        return json.load(f)


def response_schema(method, path):
    path = path.partition("?")[0].rstrip("/")
    schemas = response_schemas()
    exact = schemas.get(f"{method} {path}")
    if exact is not None:
        return exact
    for key, schema in schemas.items():
        verb, route = key.split(" ", 1)
        if verb == method and "{}" in route and re.fullmatch(re.escape(route).replace(r"\{\}", "[^/]+"), path):
            return schema
    return None


def schema_errors(schema, value, path="$", optional=False):
    """Validate the JSON Schema subset used in docs/response-schemas.json."""
    kind = {dict: "object", list: "array", str: "string", int: "number",
            float: "number", bool: "boolean", type(None): "null"}.get(type(value))
    kinds = schema.get("type")
    if kinds and kind not in kinds and not (optional and value is None):
        yield path, f"expected {' or '.join(kinds)}, got {kind}", optional
        return
    if optional and value in (None, "", [], {}):
        yield path, "optional field is null or empty", True
        return
    if isinstance(value, dict):
        required = schema.get("required", ())
        for key, child in schema.get("properties", {}).items():
            field = f"{path}.{key}"
            child_optional = optional or key not in required
            if key not in value:
                yield field, "optional field is missing" if child_optional else "required field is missing", child_optional
            else:
                yield from schema_errors(child, value[key], field, child_optional)
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            yield from schema_errors(schema["items"], item, f"{path}[{index}]", optional)


def drift_error(method, field, detail):
    return CliError(f"{run.command}: {method} response at {field}: {detail}", 4, outcome="drift",
                    hint="inspect the Wallapop read and update the response schema from a scrubbed capture before retrying")


def preview(method, path, **kw):
    params = urllib.parse.urlencode(kw.get("params") or {})
    if params: path += ("&" if "?" in path else "?") + params
    data = kw.get("json", kw.get("data"))
    if kw.get("files"):
        data = dict(data or {})
        for key, part in kw["files"].items():
            data[key] = {"filename": part[0], "content_type": part[2]} if part[0] else part[1]
    payload = json.dumps(redact(data), ensure_ascii=False)
    headers = kw.get("headers")
    header_preview = " headers=" + json.dumps(redact(headers), ensure_ascii=False) if headers else ""
    PREVIEWS.append({"method": method, "url": redact_text(path), "body": redact(data), "headers": redact(headers)})
    note(f"[preview] {method} {redact_text(path)} {payload}{header_preview}")


def get(s, path, **params):
    return call(s, "GET", path, params=params or None)


def page_rows(s, path, want, cursor=None, key="since", **params):
    """Follow the server's own cursor until at least `want` rows are collected or the run's request ceiling is hit. Whole pages only, so no row is dropped between continuations; returns (rows, next_cursor)."""
    rows, seen = [], set()
    while len(seen) < max_requests():
        if cursor in seen: raise CliError("pagination cursor repeated", 4)
        seen.add(cursor)
        q = {**params, **({key: cursor} if cursor else {})}
        r = call(s, "GET", path, raw=True, params=q or None)
        body = r.json()
        page = body["data"] if isinstance(body, dict) else body
        rows.extend(page)
        cursor = dict(urllib.parse.parse_qsl(r.headers.get("x-nextpage", ""))).get(key)
        if not page or not cursor or (len(rows) >= want and not run.all): return rows, cursor
    return rows, cursor


class FixtureSession:
    """Replay known successful reads through the regular HTTP decoders."""
    def request(self, method, url, **_):
        path = urllib.parse.urlsplit(url).path.rstrip("/")
        for pattern, fixture in recorded_reads().get(method, ()):
            if pattern.fullmatch(path):
                response = requests.Response()
                response.status_code = fixture["status"]
                body = restore_masked(fixture["body"], response_schema(method, path) or {})
                response.raw = io.BytesIO(json.dumps(body).encode())
                return response
        raise CliError("no successful fixture for this route", 1)


def restore_masked(value, schema):
    if value == "[REDACTED]":
        replacements = {"number": 0, "boolean": False, "string": "example", "null": None,
                        "object": {}, "array": []}
        return replacements.get(next(iter(schema.get("type", [])), ""), value)
    if isinstance(value, list):
        return [restore_masked(item, schema.get("items", {})) for item in value]
    if isinstance(value, dict):
        return {k: restore_masked(v, schema.get("properties", {}).get(k, {})) for k, v in value.items()}
    return value


@cache
def recorded_reads():
    fixtures = {}
    for name in sorted(os.listdir(os.path.join(DOCS, "fixtures"))):
        with open(os.path.join(DOCS, "fixtures", name), encoding="utf-8") as f:
            example = json.load(f)
        request = example.get("request", {})
        status = example.get("status") or 0
        if 200 <= status < 300 and "body" in example and request.get("path"):
            path = request["path"].split("?")[0].rstrip("/")
            fixtures.setdefault(request["method"], []).append((path, example))
    return {method: [(re.compile(re.escape(path).replace(r"\{\}", "[^/]+")), example)
                     for path, example in sorted(rows, key=lambda row: (row[0].count("{}"), row[0]))]
            for method, rows in fixtures.items()}


def object_body(payload):
    try:
        body = json.loads(payload)
    except ValueError:
        raise CliError("--data is not valid JSON", 2) from None
    if not isinstance(body, dict):
        raise CliError("--data must be a JSON object", 2)
    return body


def write_result(response):
    if not run.confirm:
        return done("")
    out(response)


def upload(s, path, file, data=None, item=None, method="POST"):
    if not os.path.isfile(file):
        raise CliError("image file does not exist", 2)
    with open(file, "rb") as image:
        files = {"image": (os.path.basename(file), image, mimetypes.guess_type(file)[0] or "image/jpeg")}
        if item is not None:
            files["item"] = (None, json.dumps(item, ensure_ascii=False))
        headers = UPLOAD_V2 if item is not None else None
        write_result(call(s, method, path, files=files, data=data, headers=headers))
