#!/usr/bin/env python3
"""Build schema-only evidence from recorded reads and optional private live captures."""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"

# Fields read unconditionally by task handlers. Other properties may be absent.
REQUIRED = {
    "/api/v3/users/me": "id",
    "/api/v3/payments/wallets/main": "amount currency",
    "/api/v3/search/section": "data data.section data.section.items data.section.items[].id data.section.items[].title data.section.items[].price data.section.items[].price.amount data.section.items[].price.currency data.section.items[].user_id data.section.items[].web_slug",
    "/api/v3/items/{}": "id title title.original price price.cash price.cash.amount price.cash.currency user user.id share_url description description.original",
    "/api/v3/categories": "categories categories[].id categories[].name",
    "/api/v3/instant-messaging/messages/unread": "unread_counter",
    "/bff/messaging/inbox": "conversations conversations[].hash conversations[].with_user conversations[].with_user.name conversations[].item conversations[].item.title conversations[].unread_messages",
    "/bff/messaging/conversation/{}": "messages messages.messages messages.messages[].timestamp messages.messages[].type with_user with_user.name item item.title",
    "/bff/delivery/deliveries/ongoing/as_buyer": "ongoing_deliveries ongoing_deliveries[].request_id ongoing_deliveries[].status",
    "/bff/delivery/deliveries/ongoing/as_seller": "ongoing_deliveries ongoing_deliveries[].request_id ongoing_deliveries[].status",
    "/api/v3/user/items/review": "data",
    "/api/v3/users/{}/items": "data",
    "/api/v3/user/items": "data",
    "/api/v3/user/items/sold": "data",
    "/api/v3/user/items/favorited": "data",
}


PAGED = {"/api/v3/users/{}/items", "/api/v3/user/items", "/api/v3/user/items/sold",
         "/api/v3/user/items/favorited"}


def observed(value):
    if value is None:
        return "null"
    return {dict: "object", list: "array", str: "string", int: "number",
            float: "number", bool: "boolean"}[type(value)]


def schema(recorded, live, required, field=""):
    samples = [v for v in [*recorded, *live] if v != "[REDACTED]"]
    kinds = sorted({observed(v) for v in samples})
    node = {"type": kinds} if kinds else {}
    records = [v for v in recorded if isinstance(v, dict)]
    current = [v for v in live if isinstance(v, dict)]
    if "object" in kinds:
        # Live captures may contain object keys derived from accounts. Only fixture
        # keys and the explicit parser contract can enter the committed schema.
        base = field + "." if field else ""
        keys = {k for v in records for k in v if "[REDACTED" not in k}
        mandatory = {k.removeprefix(base) for k in required if k.startswith(base)
                     and re.fullmatch(r"[^.\[\]]+", k.removeprefix(base))}
        keys |= mandatory
        # A field observed missing or null cannot be required, regardless of frequency.
        mandatory = {k for k in mandatory if all(v.get(k) is not None for v in records + current)
                     and any(v[k] != "[REDACTED]" for v in records + current)}
        if keys:
            node["properties"] = {
                k: schema([v[k] for v in records if k in v],
                          [v[k] for v in current if k in v], required, base + k)
                for k in sorted(keys)
            }
        if mandatory:
            node["required"] = sorted(mandatory)
    if "array" in kinds:
        item = schema([x for v in recorded if isinstance(v, list) for x in v],
                      [x for v in live if isinstance(v, list) for x in v], required,
                      field + "[]")
        if item:
            node["items"] = item
    return node


def load():
    groups = defaultdict(list)
    for file in sorted((DOCS / "fixtures").glob("*.json")):
        row = json.loads(file.read_text())
        request = row.get("request", {})
        status = row.get("status") or 0
        if 200 <= status < 300 and "body" in row and request.get("path"):
            path = request["path"].partition("?")[0].rstrip("/")
            groups[(request["method"], path)].append(row["body"])
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--live-capture", type=Path)
    parser.add_argument("--out", type=Path, default=DOCS / "response-schemas.json")
    args = parser.parse_args()
    groups, live = load(), defaultdict(list)
    routes = sorted(groups, key=lambda pair: pair[1].count("{}"))
    if args.live_capture:
        for line in args.live_capture.read_text().splitlines():
            row = json.loads(line)
            actual = row["path"].rstrip("/")
            for method, route in routes:
                if row["method"] == method and re.fullmatch(re.escape(route).replace(r"\{\}", "[^/]+"), actual):
                    live[method, route].append(row["body"])
                    break
    schemas = {}
    for (method, route), recorded in sorted(groups.items()):
        current = live[method, route]
        model = schema(recorded, current, set(REQUIRED.get(route, "").split()))
        if route in PAGED and "properties" in model and "data" in model["properties"]:
            page = model["properties"]["data"]
            # The existing pagination decoder accepts either the wrapped page or the bare array.
            model["type"] = sorted(set(model["type"]) | {"array"})
            if "items" in page:
                model["items"] = page["items"]
        # The widget type controls this field. Blank text controls were scrubbed
        # in the capture and the remaining samples were dropdown arrays.
        if route == "/api/v3/items/upload/components":
            form = model["properties"]["components"]["items"]["properties"]["data"]["properties"]
            form["value"] = {}
        schemas[f"{method} {route}"] = model
    args.out.write_text("{\n" + ",\n".join(
        f"  {json.dumps(key)}: {json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))}"
        for key, value in schemas.items()
    ) + "\n}\n")
    print(f"{len(schemas)} schemas from {sum(map(len, groups.values()))} fixtures and {sum(map(len, live.values()))} live responses")


if __name__ == "__main__":
    main()
