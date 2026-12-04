#!/usr/bin/env python3
"""Print the reason for each parser command and the decisions from the cleanup."""
import argparse
import csv
import os
import re
import runpy
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Generated commands have wire help. Record the user workflows here instead.
WORKFLOWS = {
    "contact support or manage a claim": (
        "ai-pg/", "claim-forms/", "claims", "zendesk/", "/dispute", "/claim_period",
    ),
    "manage shipments, pickups, checkout or offers": (
        "/delivery/", "bff/delivery/", "/active-purchases", "payments/local",
        "/interaction-routing", "/charge_user/", "conversations/{}/buyer-phone-number",
    ),
    "manage Pro plans and paid listing promotions": (
        "/subscriptions", "/subscription", "/protool/", "/pros-statistics",
        "/visibility/", "/promotions/", "/smartbump", "/pay-per-listing/",
        "/payments/packs", "/payments/products", "/pack-order/", "/perks",
    ),
    "manage funds, payment methods, invoices or tax records": (
        "/payments/", "bff/payments/", "/fiscal/", "/billing-info",
    ),
    "search for items or choose the right category and attributes": (
        "/search/", "/suggesters/", "/categories", "/attributes/", "/fashion/",
        "/countries/", "/navigation/categories", "/vertical",
    ),
    "check or manage saved searches and favourites": (
        "/searchalerts/", "/favorite-lists", "/favorite",
    ),
    "read or manage chat conversations": (
        "/instant-messaging/", "bff/messaging/", "/chat-type",
    ),
    "check transactions or leave reviews": (
        "bff/sales/", "/sales", "/reviews", "/items/review",
    ),
    "create or manage listings, drafts and stock": (
        "/items", "/steps", "/upload/", "/suggested-item-data/", "/stock/",
        "/catalog-management/", "/statistics/",
    ),
    "manage a profile, account access, privacy or notification settings": (
        "/access", "api/auth/", "/mfa/", "/verification/", "/notifications/",
        "/users/", "/user/", "/user-consents", "bff/user/",
    ),
}
SPECIFIC_TASKS = {
    "bff-personal-impact-stats": "read the environmental impact reported for my transactions",
    "check-purchasable": "check whether an item can be bought",
    "record-assessment-attempt": "use the assessment step when a transaction requires it",
    "sdui": "read server-provided flow details for a specific resource",
}


def generated_task(name, route):
    if name in SPECIFIC_TASKS:
        return SPECIFIC_TASKS[name]
    for description, fragments in WORKFLOWS.items():
        if any(fragment in route for fragment in fragments):
            return description
    raise SystemExit(f"Missing user task for {name} ({route})")


def subcommands(parser):
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            yield from action.choices.items()


def update_readme(check):
    help_text = subprocess.check_output(
        [sys.executable, str(ROOT / "wallapop"), "--help"], cwd=ROOT, text=True
    ).rstrip()
    start = "<!-- command-inventory:start -->"
    end = "<!-- command-inventory:end -->"
    readme = ROOT / "README.md"
    current = readme.read_text(encoding="utf-8")
    block = f"{start}\n```text\n{help_text}\n```\n{end}"
    updated, count = re.subn(re.escape(start) + r".*?" + re.escape(end),
                             lambda _: block, current, flags=re.S)
    if count != 1:
        raise SystemExit("README must contain one command inventory block")
    if updated != current:
        if check:
            raise SystemExit("README command inventory is stale. Run scripts/command-inventory.py --readme.")
        readme.write_text(updated, encoding="utf-8")


def main():
    os.environ.pop("CLI_NO_ACTIONS", None)
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--readme", action="store_true", help="regenerate the README help")
    mode.add_argument("--check", action="store_true", help="fail if the README help is stale")
    args = parser.parse_args()
    if args.readme or args.check:
        return update_readme(args.check)
    cli = runpy.run_path(str(ROOT / "wallapop"))
    with (ROOT / "scripts" / "removed-commands.tsv").open(encoding="utf-8") as source:
        removed = list(csv.DictReader(source, delimiter="\t"))
    commands = dict(subcommands(cli["p"]))
    deleted = {row["command"] for row in removed}
    if len(deleted) != len(removed) or deleted & commands.keys():
        raise SystemExit("Duplicate DELETE rows or deleted commands still reachable")
    print("decision\tcommand\tcategory\tuser task or evidence")
    for name, parser in sorted(commands.items()):
        description = parser.description
        if name in cli["ACTIONS"]:
            _, route, _ = cli["ACTIONS"][name]
            description = generated_task(name, route)
        print(f"KEEP\t{name}\t-\t{description}")
        for verb, child in sorted(subcommands(parser)):
            print(f"KEEP\t{name} {verb}\t-\t{child.description}")
    print("KEEP\tapi\t-\tdiscover or run advanced commands")
    for row in removed:
        print(f"DELETE\t{row['command']}\t{row['category']}\t{row['method']} {row['route']}. {row['evidence']}")
    counts = Counter(row["category"] for row in removed)
    keep = len(commands) + sum(1 for parser in commands.values() for _ in subcommands(parser)) + 1
    task_rows = [usage for _, rows in cli["TASK_GROUPS"] for usage, _ in rows]
    front_door = {usage.split()[0] for usage in task_rows}
    print(f"SUMMARY\tKEEP={keep}\tDELETE={len(removed)} (a={counts['a']}, b={counts['b']}, c={counts['c']})\t"
          f"top-level help entries={len(task_rows)}; task groups/commands={len(front_door)}; "
          f"api names={len(cli['HELP'])}; endpoint-backed names={len(commands.keys() - cli['LOCAL_COMMANDS'])}")



if __name__ == "__main__":
    main()
