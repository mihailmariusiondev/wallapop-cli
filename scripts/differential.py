#!/usr/bin/env python3
"""Compare Wallapop read tasks with a browser page using a private case file.

Each case names argv, url, and three or more fields. Fields define the CLI's
dotted path and a CSS selector plus optional attribute for the DOM value.
An optional rows path and key (unique CSS match template containing {key})
scope fields to a row. Use a verified, read-only page for every URL.
"""

import argparse
from datetime import datetime, UTC
import json
import os
from pathlib import Path
import re
import subprocess
import time
from urllib.parse import urlsplit

READ_TASKS = {
    "me", "wallet", "search", "item", "seller", "categories", "favorites", "saved-searches",
    "inbox", "chat", "unread", "listings", "listing show", "listing buyers", "sales-ongoing",
    "deliveries", "delivery", "reviews", "pending-reviews",
}
FORBIDDEN = {"--confirm", "--send", "--commit", "--live-form", "--param", "--cursor"}
DOM = """(specs => {
  const title = document.title;
  const status = performance.getEntriesByType("navigation")[0]?.responseStatus;
  const blocked = [403,429].includes(status) || /^(Just a moment|Access denied|Attention Required|Too Many Requests)/i.test(title)
    || !!document.querySelector('form#challenge-form,script[src*="/cdn-cgi/challenge-platform/"]');
  const read = ({ scope, selector, attribute, json_path, property, pattern, join, status_of }) => {
    const root = scope ? document.querySelector(scope) : document;
    const node = selector ? root?.querySelector(selector) : root;
    if (status_of === "exists") return root ? !!node : null;
    if (!node) return null;
    if (json_path) {
      try { return json_path.split(".").reduce((v,k) => v?.[k],JSON.parse(node.textContent)) ?? null; }
      catch { return null; }
    }
    if (status_of === "disabled") return node.disabled || node.getAttribute("aria-disabled") === "true";
    const value = property ? node[property] : attribute ? node.getAttribute(attribute) : node.innerText?.trim();
    if (!pattern || typeof value !== "string") return value ?? null;
    const match = value.match(new RegExp(pattern, "m"));
    return join ? match?.slice(1).join(join) ?? null : match?.[1] ?? null;
  };
  return { blocked, status, url: location.href, title, fields: specs.map(spec => ({
    found: !spec.scope || !!document.querySelector(spec.scope), value: read(spec)
  })) };
})"""


def task(argv):
    return " ".join(argv[:2]) if argv[0] == "listing" else argv[0]


def validate_case(case):
    argv = case["argv"]
    url = urlsplit(case["url"])
    if (not argv or task(argv) not in READ_TASKS or any(a.split("=")[0] in FORBIDDEN for a in argv)
            or url.scheme != "https" or url.hostname not in {"es.wallapop.com", "www.wallapop.com"}):
        raise ValueError("case needs a read task and an HTTPS Wallapop page")
    # Conversation pages send seen receipts in the web app. Use a read-only
    # inbox overview if comparing conversation metadata.
    if re.search(r"/(?:chat|conversation|payment|checkout|logout|signout)(?:/|$)", url.path):
        raise ValueError("case points to a page that may act on the account")
    if len({field["cli"] for field in case["fields"]}) < 3:
        raise ValueError("three independent fields are required")


def get(value, path):
    for part in filter(None, path.split(".")):
        value = value[int(part)] if isinstance(value, list) else value[part]
    return value


def canon(value, mode):
    if value is None:
        return None
    value = " ".join(str(value).split()).casefold()
    if mode == "currency":
        return "eur" if "€" in value or value in {"eur", "euro", "euros"} else value
    if mode == "money":
        value = re.sub(r"(?:€|eur|\s)", "", value)
        if "," in value:
            value = value.replace(".", "").replace(",", ".")
        try:
            return float(value)
        except ValueError:
            return value
    if mode == "profile-slug":
        parts = urlsplit(value).path.strip("/").split("/")
        return parts[1] if len(parts) >= 2 and parts[0] == "user" else value
    if mode == "path":
        return urlsplit(value).path.rstrip("/")
    return value


def browser(args, *argv):
    result = subprocess.run([
        "flock", "-E", "73", "-w", "55", args.lock, "timeout", "20",
        "agent-browser", "--session", args.session, "--cdp", str(args.cdp), "--json", *argv,
    ], capture_output=True, text=True, check=False)
    if result.returncode or not result.stdout:
        raise RuntimeError(f"browser {argv[0]} exited {result.returncode}")
    envelope = json.loads(result.stdout)
    if not envelope["success"]:
        raise RuntimeError(f"browser {argv[0]} rejected the request")
    return envelope["data"]


def cli_read(args, argv):
    result = subprocess.run([*args.cli, "--json", *argv], capture_output=True, text=True,
                            env={**os.environ, "WALLAPOP_MIN_REQUEST_GAP": "10"}, timeout=110)
    envelope = json.loads(result.stdout)
    if result.returncode:
        return None, envelope["outcome"], (envelope.get("error") or {}).get("message")
    return envelope["data"], "ok", None


def rows_and_fields(case, data):
    rows = get(data, case.get("rows", ""))
    if "rows" not in case:
        rows = [rows]
    if selection := case.get("select"):
        mode = selection.get("normalize")
        rows = [row for row in rows if canon(get(row, selection["key"]), mode) == canon(selection["value"], mode)]
    fields = []
    for row in rows[:case.get("sample", 1)]:
        scope = case.get("scope", "")
        if "{key}" in scope:
            key = str(canon(get(row, case["key"]), case.get("key_normalize")))
            if not re.fullmatch(r"[\w./%-]+", key):
                raise ValueError("row keys in CSS must be URL- or ID-safe")
            scope = scope.replace("{key}", key)
        for field in case["fields"]:
            fields.append({**field, "scope": field.get("scope", scope), "expected": get(row, field["cli"])})
    return fields


def compare(args, case, target_id):
    data, status, reason = cli_read(args, case["argv"])
    if status != "ok":
        return {"status": status, "reason": reason}
    read_at = datetime.now(UTC)
    fields = rows_and_fields(case, data)
    if not fields:
        return {"status": "empty", "reason": "no item to compare"}
    time.sleep(10)
    navigation = browser(args, "open", case["url"])
    if navigation.get("targetId") != target_id:
        raise RuntimeError("browser navigated a different tab")
    if navigation.get("status") in (403, 429):
        return {"status": "halted", "http": navigation["status"]}
    time.sleep(case.get("settle", 0))
    specs = [{k: v for k, v in f.items() if k not in ("cli", "expected", "normalize")} for f in fields]
    witness = browser(args, "eval", DOM + "(" + json.dumps(specs) + ")")["result"]
    if witness["blocked"]:
        return {"status": "halted", "http": witness.get("status"), "reason": "browser block or challenge"}
    browser_at = datetime.now(UTC)
    results = []
    missing_scopes = 0
    for field, observed in zip(fields, witness["fields"], strict=True):
        if not observed["found"] and case.get("intersection"):
            missing_scopes += 1
            continue
        value = observed["value"]
        mode = field.get("normalize")
        expected, actual = canon(field["expected"], mode), canon(value, mode)
        results.append({"field": field["cli"], "cli": field["expected"], "page": value,
                        "match": actual is not None and actual == expected})
    if not results:
        return {"status": "unproven", "reason": "no common DOM row found", "missing_fields": missing_scopes}
    return {
        "status": "compared" if (browser_at - read_at).total_seconds() <= 60 else "outside minute",
        "duration_seconds": round((browser_at - read_at).total_seconds(), 2),
        "cli_at": read_at.isoformat(), "page_at": browser_at.isoformat(),
        "page": witness["url"], "fields": results, "fields_without_a_common_row": missing_scopes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("cases", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--cli", nargs="+", default=["wallapop"])
    parser.add_argument("--session", default="wallapop-cli-differential")
    parser.add_argument("--lock", default="/tmp/wallapop-cli-differential.lock")
    parser.add_argument("--cdp", type=int, default=int(os.environ.get("WALLAPOP_CDP_PORT", "9222")), help="DevTools port of the logged-in Chrome (default: WALLAPOP_CDP_PORT or 9222)")
    parser.add_argument("--min-commands", type=int, default=8, help="minimum unique commands for this run")
    args = parser.parse_args()
    if args.min_commands < 1:
        parser.error("--min-commands must be at least one")
    if not args.report.resolve().is_relative_to("/tmp"):
        parser.error("the report must stay in /tmp")
    cases = json.loads(args.cases.read_text())
    for case in cases:
        validate_case(case)

    os.umask(0o077)
    rows = []
    tab = browser(args, "tab", "new", "about:blank")
    try:
        for case in cases:
            try:
                row = compare(args, case, tab["targetId"])
            except (OSError, KeyError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
                row = {"status": "unproven", "reason": str(error)}
            rows.append({"case": case["name"], "task": task(case["argv"]), **row})
            args.report.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n")
            print(case["name"], row["status"], sum(f["match"] for f in row.get("fields", [])),
                  "/", len(row.get("fields", [])), flush=True)
            if row["status"] == "halted":
                break
            time.sleep(10)
    finally:
        listing = browser(args, "tab", "list")
        current = next((t["tabId"] for t in listing["tabs"] if t["targetId"] == tab["targetId"]), None)
        if current is not None:
            browser(args, "tab", "close", current)

    compared = [r for r in rows if r["status"] == "compared"]
    fields = [f for r in compared for f in r["fields"]]
    matches = sum(f["match"] for f in fields)
    commands = len({r["task"] for r in compared})
    read_variants = len({r["case"] for r in compared})
    print(f"{commands} commands and {read_variants} cases, {matches}/{len(fields)} fields matched within one minute")
    return 0 if commands >= args.min_commands and len(fields) == matches and len(compared) == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
