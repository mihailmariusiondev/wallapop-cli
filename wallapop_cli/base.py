"""What every module shares: settings, the run's flags, the error type and what gets printed (redacted)."""
import difflib
import json
import os
import re
import shlex
import sys
import types
from datetime import datetime

from cli_session.chrome import chrome_major

CONFIG_FILE = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "wallapop-cli/config")


def read_config():
    """Optional KEY=VALUE file with non-secret settings; the environment always wins over it."""
    values = {}
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            for line in f:
                key, sep, value = line.strip().partition("=")
                if sep and not key.startswith("#"):
                    values[key.strip()] = value.strip().strip("\"'")
    except FileNotFoundError:
        pass
    except OSError as e:
        print(f"settings not read ({type(e).__name__}): {CONFIG_FILE}", file=sys.stderr)
    return values


CONFIG = read_config()


def setting(key, default=""):
    return os.environ.get(key) or CONFIG.get(key) or default


VERSION = "2.1.0"
PROFILE = os.path.expanduser(setting("WALLAPOP_CHROME_PROFILE", "~/.config/google-chrome"))  # Chrome user-data dir holding the logged-in session
COOKIE_FILE = os.path.expanduser(setting("WALLAPOP_COOKIE_FILE", os.path.join(os.environ.get("XDG_DATA_HOME") or "~/.local/share", "wallapop-cli/cookies.txt")))  # Netscape jar, 0600; used instead of Chrome once it exists; every login rewrites its session cookie
UA = setting("WALLAPOP_USER_AGENT") or f"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{chrome_major(PROFILE)}.0.0.0 Safari/537.36"  # the user's own Chrome
API = "https://api.wallapop.com"
WEB = "https://es.wallapop.com"
VERSION_URL = "https://web-static.wallapop.com/version.json"  # the web app polls it (`${cdnUrl}version.json`); X-AppVersion = version without dots
FLOW_GET = re.compile(r"^/api/auth/go-to-signout$|/(?:payment/start|start_3ds|start_user_interaction|setup_intent_secret|zendesk/auth)(?:/|$)")
STATE_GET = re.compile(r"^/api/v3/ai-pg/chatbot$")  # a GET the CLI can complete that opens a support chat on the account: handled as a write (previews unless --confirm)
SUPPORT_LIMITS = {"query": (1, 255), "subject": (1, 30), "description": (60, 240)}  # Wallapop's own, from the web bundle (chunk AS6IHDAD)
UPLOAD_V2 = {"Accept": "application/vnd.upload-v2+json"}  # header the web sends on item create/update
PUBNUB = {"pub": setting("WALLAPOP_PUBNUB_PUB"), "sub": setting("WALLAPOP_PUBNUB_SUB")}  # the PubNub keys of the Wallapop web client (visible in its JS bundle); chat reply/read need them
MAX_CHARS = 300  # the web chat box cuts here
STATE = os.path.expanduser(setting("WALLAPOP_STATE_DIR", "~/.local/state/wallapop-cli"))  # shared request clock + 429/403 cool-down

MIN_REQUEST_GAP = 1
try:
    MIN_REQUEST_GAP = max(1, min(60, int(setting("WALLAPOP_MIN_REQUEST_GAP", "1"))))
except ValueError:
    print("WALLAPOP_MIN_REQUEST_GAP is not a number of seconds: using 1", file=sys.stderr)
SESSION_COOKIE = "__Secure-next-auth.session-token"
SCHEMA = 2  # family envelope; 1 had error.code = the exit code (a number)
BROWSER_CMD = setting("WALLAPOP_BROWSER_CMD")  # optional command that starts that Chrome, shown in the login hint
LOGIN_STEP = "open es.wallapop.com once in the user's Chrome (the profile at WALLAPOP_CHROME_PROFILE), logged in" + (f" (start it with `{BROWSER_CMD}`)" if BROWSER_CMD else "") + ", then retry"

# what the command line asked of this run, and what the run has seen so far: one object, so every module reads and sets the same
run = types.SimpleNamespace(
    confirm=False,  # fail closed: every non-GET previews offline unless --confirm (and no --dry-run) is given
    json=False,
    all=False,  # --all: rule 16 lifts the 20-request ceiling of a run to 200 and ignores --limit
    fields=None,  # --fields: keys kept in each row of a list result
    strict_drift=False,
    command="",
    more="",  # the next page the last answer named (x-nextpage), so a list command that cannot follow it still says it was cut
    min_gap=MIN_REQUEST_GAP,
)
ARGV = []  # the arguments being parsed, for the hint of a usage error
DRIFT_WARNINGS = []
PREVIEWS = []  # requests a preview printed, reported by done()
STAGES = []  # one entry per write request sent: {"request", "landed": True | False (4xx, nothing changed) | None (unknown)}
EXITS = {0: "ok or offline preview", 1: "local failure (bad local input, unexpected response shape)", 2: "usage", 3: "authentication: no session or an expired one",
         4: "upstream unavailable or rejected", 5: "blocked: HTTP 403/429 or browser challenge; cool-down stored, every later command halts",
         6: "a write that may have landed (unconfirmed: read it back, never retry)"}


class CliError(Exception):
    """Exit codes: see EXITS (family table, 28/11/2026)."""
    def __init__(self, msg, code=1, http=None, hint=None, outcome=None):
        super().__init__(msg); self.code, self.http, self.hint, self.outcome = code, http, hint, outcome


def write_happened():
    """None if any write may have landed (whatever landed before it), else True if one landed, else False. A later rejection never hides an earlier landed write."""
    states = [x["landed"] for x in STAGES]
    return None if None in states else True in states


def fields(value):
    return value if isinstance(value, dict) else {}


def when(ms):
    return datetime.fromtimestamp(int(ms) / 1000).strftime("%Y-%m-%d %H:%M")


def note(msg):
    print(redact_text(msg), file=sys.stderr if run.json else sys.stdout)


SECRET = re.compile(r"password|token|secret|authorization|cookie|card|iban|apikey|api_key|session|^(?:auth|key|device_id)$", re.I)
JWT = re.compile(r"eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*|(?i:Bearer)\s+(?!\[REDACTED)[\w.~+/=-]{16,}")
HEADER = re.compile(r"authorization|cookie", re.I)  # header values are the WHOLE line: `Basic <t>`, `a=1; b=2; Path=/`
KEYED = re.compile(r"""(?i)(?<![\w-])(?:\\*["'])?(?:[\w-]*(?:password|token|secret|authorization|cookie|card|iban|apikey|api_key|session)[\w-]*|auth|key|device_id)(?:\\*["'])?\s*[:=]\s*(?:Bearer\s+)?""")


def _span(s, i, line=False):
    """End index of the value starting at s[i]: a balanced JSON/repr array or object, a quoted string, or a bare word (line=True: the rest of the line, for header values with spaces and `;`). Unterminated -> end of text."""
    if i >= len(s): return i
    if s[i] in "[{":
        depth, q, j = 0, None, i
        while j < len(s):
            c = s[j]
            if q:
                if c == "\\": j += 1
                elif c == q: q = None
            elif c in "\"'": q = c
            elif c in "[{": depth += 1
            elif c in "]}":
                depth -= 1
                if depth == 0: return j + 1
            j += 1
        return len(s)
    m = re.match(r"""\\*(["'])(?:\\.|(?!\1).)*(?:\1|$)""", s[i:], re.S)
    if m: return i + m.end()
    return i + len(re.match(r"[^\r\n]*" if line else r"""[^\s"'&,}\]]*""", s[i:]).group())


def redact_text(s):
    """Mask secrets inside free text (URLs with a query, error bodies, previews): the WHOLE value (string, array or object, any length) after a sensitive `key=` / `"key":`, plus bare JWTs."""
    s = str(s); o = []; pos = 0
    for m in KEYED.finditer(s):
        if m.start() < pos: continue
        o.append(s[pos:m.end()] + "[REDACTED]"); pos = _span(s, m.end(), bool(HEADER.search(m.group())))  # shortcut: a bare Authorization/Cookie value eats the rest of the line, so a `?cookie=x&page=2` loses `&page=2`; safe over informative
    return JWT.sub("[REDACTED]", "".join(o) + s[pos:])


def redact_body(text, limit=None):
    """Redact an HTTP body: parse JSON and redact by structure first, else by text; truncate only AFTER redacting."""
    try: text = json.dumps(redact(json.loads(text)), ensure_ascii=False)
    except (ValueError, TypeError): text = redact_text(text)
    return text[:limit] if limit else text


PROSE = {"text", "last", "title", "original", "item", "description", "with", "comments", "keywords"}  # what people wrote: "card: 128GB" is no secret there


def redact(value):
    """Redact credential/payment/session fields recursively in everything the CLI prints, without changing the request that is sent."""
    if isinstance(value, dict): return {k: "[REDACTED]" if SECRET.search(str(k)) else JWT.sub("[REDACTED]", v) if k in PROSE and isinstance(v, str) and not v.startswith(("http://", "https://")) else redact(v) for k, v in value.items()}
    if isinstance(value, list): return [redact(v) for v in value]
    if isinstance(value, str): return redact_text(value)
    return value


def emit(**body):
    print(json.dumps({"schema_version": SCHEMA, "ok": True, "outcome": "ok", "exit_code": 0, "data": None, "error": None, **body}, ensure_ascii=False, indent=1))


def out(data, lines=None, **extra):
    """--json: {"schema_version":2,"ok":true,"outcome":"ok","exit_code":0,"data":...} ; text mode: the human lines. A list also gets `truncated` and `next_cursor` beside `data` (CONTRACT rule 8)."""
    if data is None and PREVIEWS: return done("")  # a flow GET that only previewed
    data = redact(data)
    if run.fields and isinstance(data, dict):  # inbox, chat: the rows sit inside the object
        data = {k: project(v, run.fields) if k in ("chats", "messages") and v else v for k, v in data.items()}
    if run.fields and isinstance(data, list) and data and all(isinstance(r, dict) for r in data): data = project(data, run.fields)
    if isinstance(data, list): extra = {"truncated": bool(extra.get("next_cursor") or run.more), "next_cursor": None, **extra}
    groups = {}  # one warning per field, not per row
    for warning in DRIFT_WARNINGS: groups.setdefault(re.sub(r"\[\d+\]", "[*]", warning), []).append(warning)
    warnings = [same[0] if len(same) == 1 else f"{key} ({len(same)} times)" for key, same in groups.items()]
    if not run.json:
        for warning in warnings:
            print(redact_text(warning), file=sys.stderr)
    if run.json: emit(ok=True, outcome="ok", exit_code=0, data=data, **extra, **({"warnings": warnings} if warnings else {}))
    else:
        print("\n".join(JWT.sub("[REDACTED]", l) for l in lines) if lines is not None else json.dumps(data, ensure_ascii=False, indent=1))
        if more := how_to_get_more(data, **extra): print(f"this list is cut: {more}", file=sys.stderr)


def how_to_get_more(data, truncated=False, next_cursor=None, **_):
    if next_cursor: return f"add --cursor {shlex.quote(str(next_cursor))} for the next page"
    if isinstance(data, dict) and "next_cursor" in data and data.get("truncated"): return "a larger -n shows more"  # chat, seller
    if truncated and run.more: return f"the site's next page is {run.more} (--param, where the command takes it)"


def project(rows, wanted):
    known = {k for r in rows for k in r}
    for f in wanted:
        if f not in known:
            close = difflib.get_close_matches(f, sorted(known), 1, 0.6)
            raise CliError(f"unknown field {f!r} in --fields", 2, hint=(f"Did you mean {close[0]!r}? " if close else "") + "The fields of this command's rows: " + ", ".join(sorted(known)) + ".")
    return [{f: r.get(f) for f in wanted} for r in rows]


def done(msg, *, deferred=None, **data):
    """Result of a write. A preview reports the requests it printed and how to execute them."""
    if not run.confirm:
        if run.json:
            info = {"requests": PREVIEWS, "next_step": "add --confirm to execute"}
            if deferred: info["deferred"] = deferred
            emit(ok=True, outcome="preview", exit_code=0, dry_run=True, data=info)
        else:
            if deferred: print(deferred)
            print("preview only, nothing was sent: add --confirm to execute")
        return
    out({"message": msg, **data}, [msg])


def check_support(body):
    """Wallapop's text limits, checked before any request (exit 2)."""
    for key, (lo, hi) in SUPPORT_LIMITS.items():
        v = body.get(key) if isinstance(body, dict) else None
        if isinstance(v, str) and not lo <= len(v.strip()) <= hi:
            raise CliError(f"support {key} must be {lo}-{hi} characters (Wallapop's limit), got {len(v.strip())}", 2)


def browser_only():
    """Browser-navigation GETs (payment/3-D Secure start, sign-out, chatbot, support SSO): the CLI cannot complete them, so they only preview."""
    if run.confirm: raise CliError("this is a browser-navigation URL the CLI cannot complete; it only previews (run without --confirm)", 2)


def query_pairs(items):
    """Keep repeated query keys in order as sent by the web client."""
    pairs = []
    for item in items:
        k, sep, v = item.partition("=")
        if not k or not sep: raise CliError("expected KEY=VALUE with a non-empty key", 2)
        pairs.append((k, v))
    return pairs


def kv(items):
    pairs = query_pairs(items)
    keys = [k.lower() for k, _ in pairs]  # header names ignore case
    if twice := {k for k in keys if keys.count(k) > 1}:
        raise CliError(f"{', '.join(sorted(twice))} given twice: only one value can be sent", 2)
    return dict(pairs)


def query_values(items):
    """kv for a query string: a repeated key keeps all its values."""
    values = {}
    for k, v in query_pairs(items): values.setdefault(k, []).append(v)
    return values


def max_requests():
    return 200 if run.all else 20


HERE = os.path.dirname(os.path.realpath(__file__))
# beside the package in the installed wheel, one level up in a checkout
DOCS = next(os.path.normpath(d) for d in (os.path.join(HERE, "docs"), os.path.join(HERE, "..", "docs")) if os.path.isdir(d))


# --- inventoried actions without a hand-written command: column `api` of docs/inventory.tsv ---------
# The inventory records whether each action is a read or an unexecuted write.
with open(os.path.join(DOCS, "inventory.tsv"), encoding="utf-8") as f: INVENTORY = [r for r in (l.rstrip("\n").split("\t") for l in f) if len(r) > 7 and r[6] == "site"]
ACTIONS = {r[7]: (r[0], r[2], r[3]) for r in INVENTORY if r[7] != "-"}


LOCAL_COMMANDS = {"selftest", "doctor", "drift", "inbox", "seller", "pending-reviews", "listing", "ship", "dispute", "dispute-accept", "dispute-escalate", "support", "offer"}  # no route of their own (tasks compose mapped routes), so absent from docs/inventory.tsv
SLUG = {1: "local_error", 2: "usage", 3: "auth", 4: "upstream_error", 5: "halted"}
NEXT_STEP = {1: "check the input and the endpoint fixture", 2: "fix the arguments: wallapop COMMAND --help", 3: LOGIN_STEP,
             4: "retry once later if it was a read; a write is never retried", 5: "wait for the cool-down (doctor shows it); do not retry"}
