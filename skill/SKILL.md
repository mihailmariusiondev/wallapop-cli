---
name: wallapop-cli
description: "Wallapop via the wallapop CLI: search, chats, my listings, favourites, sales, shipping (vender, comprar)."
---
# Wallapop CLI

Use the installed `wallapop` command. `wallapop --help` lists the task commands grouped by job; `wallapop COMMAND --help` gives the arguments. Advanced commands live under `wallapop api --help` (`wallapop api NAME`, or the plain old name). Rules and contract: the repo's `README.md`.

## Task commands first

- Inbox: `wallapop --json inbox --unread` (rows carry `role`: `seller` = a chat about my listing, `buyer` = someone else's item), then `chat CONVERSATION_ID -n 20`. `chats`, `chat` and `unread` keep their stable layout for scripts. A buyer's offer (system line «X ha hecho una oferta…»): `wallapop --json offer CONVERSATION_ID`, then `offer --offer-id OFFER_ID` with the `offer_id` it printed and `--accept`, `--decline` or `--counter EUR` (previews until `--confirm`; without the id it refuses, because a newer offer may have arrived).
- Reply: `wallapop --json reply CONVERSATION_ID "TEXT"` (max 300 chars, quote the text) previews the message offline and resolves the chat participants at execution.
- Support: `wallapop --json support "QUESTION"` (max 255 chars, quoted) opens Wallapop's support chat, sends the question and prints the answer; preview until `--confirm`, and the chat is opened only then. It sends two requests (open the chat, send), so show the preview first. `--chat CHAT_ID` (from the earlier answer) continues the same chat. Ticket subject is 1-30 chars and description 60-240; longer or shorter exits 2 before any request.
- Listings: `listings` / `listings --sold`; `listing show ITEM_ID` (detail plus views and favourites); `listing buyers ITEM_ID`; `listing reserve|unreserve|sold|pause|resume|renew|delete ITEM_ID`; a sale in person to someone from the chats: `listing sold ITEM_ID --buyer USER_ID` (USER_ID = `id` of `listing buyers ITEM_ID`, the inbox `with_id`), which records the buyer instead of "sold outside" and prints the `sale_id` to review them; without `--buyer` nobody can be reviewed; `listing photo-add|photo-delete`; `listing create FILE --data JSON`.
- Price, title or description: `listing edit ITEM_ID --price 45` (or `--title`, `--description`) previews the requested change offline. At execution it builds the complete update from the listing's edit form, as [the listing edit instructions](references/listing-edit.md) describe; if it says the form lacks the field, build the body by hand with `wallapop api edit`.
- Buying: `search WORDS --max-price N -n 10`, `item ITEM_ID`, `seller USER_ID` (profile, reviews and listings in one call), `favorites`, `saved-searches`.
- Sales and shipping: `sales-ongoing`, `deliveries` (as seller) or `deliveries --buyer`, `delivery REQUEST_ID` (or `TRANSACTION_ID --by transaction`), `ship REQUEST_ID` (how a sale can be sent; `--mode POST_OFFICE` chooses it, accepts the sale and creates the label: only with the user's yes), `reviews`, `pending-reviews` (`--all` when `unchecked` is above 0 or `truncated` is true; widen with `--days N`), `review-create SALE_ID --stars N`. SALE_ID is the `sale_id` of `pending-reviews` (sales I have not reviewed yet, as seller or buyer, last 30 days), not the delivery request id that `delivery` and `dispute` take; `review-create` also accepts the item or chat id of the sale, resolves the sale itself (two reads, more for a sale of a later page, also in the preview) and refuses any other id with a hint. A buyer's dispute: `dispute REQUEST_ID` (status, claim, return deadline and the dispute id), then `dispute-accept DISPUTE_ID` or `dispute-escalate DISPUTE_ID "REASON"` (60-1000 characters, Wallapop decides).

## Start with doctor

`wallapop --json doctor` is offline: it reports the cookie source, the Chrome profile, whether the Wallapop session cookie is present or expired, the state paths and any 429/403 cool-down. `doctor --live` makes one request (the website's session endpoint, no API login) when you need the server's verdict. Never run a login attempt to find out. The session renews itself: every login rewrites the cookie jar with the fresh 30-day session cookie, so it only lapses after a month unused. If `data.next_step` is set (session expired), ask the user to log in to es.wallapop.com in the Chrome profile `WALLAPOP_CHROME_PROFILE` points to; do not retry commands in a loop.

`wallapop selftest` replays the read tasks with packaged fixtures. Use `wallapop selftest --live` for a paced site check that discovers its own IDs. Exit 4 with `outcome: "drift"` names the changed response field. An optional field of the wrong type warns by default (`--soft-drift`); a missing or empty one is normal. Use `--strict-drift` to fail on optional changes, absences included.

## Writes are previews until `--confirm`

Listing pause requires Wallapop PRO. Listing resume uses the web action for eligible on-hold listings. Both commands preview offline.

- Every write (`reply`, every `listing` change, `favorite`, saved searches, `archive`, `block`, `review-create` and every endpoint write) prints its method, URL and body and sends nothing. Add `--confirm` only for a write the user approved. `--dry-run` forces a preview and wins over `--confirm`. Flags are never abbreviated (`--conf` is a usage error). Secret-looking keys or bearer values in `--data`/`--header`/`--param`/`--field`/`--form` are refused (exit 2): pipe the body with `--data-stdin`.
- `--json` and `--confirm` work before or after the command. A preview answers `outcome: "preview"` with `data.requests[]`. `reply` and `listing edit` mark fields resolved at execution in `data.deferred`.
- Show the exact preview in chat first. A write is never retried: on exit 6 with `outcome: "unconfirmed"` (`error.write_happened: "unknown"`; a 403, 429 or challenge on the write too, after its cool-down) read the item or chat back before anything else; `error.writes[]` lists each request sent and whether it landed. Confirm a sent reply with `chat ID`; every further message is a separate approval.
- Requests are paced 1-2 s apart across processes. Exit 5 (HTTP 403/429 or a Cloudflare challenge) halts every command for the `Retry-After` cool-down (`doctor` shows the end time); wait, do not work around it. Exits: `doctor --json` → `data.exit_codes`.
- `wallapop --json drift --live` (no login) says whether the web version, bundle or the `categories` shape changed since the last check; on drift, update the inventory as COVERAGE.md says before trusting old routes.

## Advanced layer

- `wallapop api --help` lists the endpoint commands with one line each; the repo maps each endpoint to its command in `docs/inventory.tsv`; `docs/fixtures/NAME.json`, where there is one, shows the inputs of the request or the refusal it got.
- Listing wizard: `upload-next-step`, `upload-draft-photo`, `item-form-components`, `create-item`; categories and brands from `categories` and `attributes-brand-options`.
- `password-change --password-stdin` takes both passwords on stdin; never put a password in arguments.
- No fixture: the exact body or parameters of that endpoint were not established, or it takes none.

```bash
wallapop --json doctor
wallapop --json search "bicicleta" --max-price 80 -n 5
wallapop --json inbox --unread
wallapop --json reply CONVERSATION_ID "hola, sigue disponible?"   # preview
wallapop --json listing edit ITEM_ID --price 45                    # preview of the full update
```

## Traps

- Pipes: `set -o pipefail` first, or the exit code you see is the pipe's, not the CLI's. Never `| head -c N` on JSON (it cuts the envelope mid-object): use `--json | jq '...'` or the limit flag (`-n N`).
- Exit codes: 0 ok or preview, 1 local failure, 2 usage (fix the arguments), 3 not logged in or session expired, 4 upstream failed or response drift, 5 blocked or cool-down (stop and report, never loop), 6 `unconfirmed` (a write may have landed: read it back, never resend). Read `ok`, `outcome`, `exit_code` and the `next_step` hint of the JSON envelope, not the message text.
- Flags: the limit is `wallapop --json search bike -n 5`; price filters are `--min-price`/`--max-price` (`wallapop --json search bike --max-price 80`); chat and reply take the id as a positional (`wallapop --json chat CONVERSATION_ID -n 20`).
- Paging: a run sends at most 20 requests and returns `next_cursor` (`--cursor` resumes it); `--all` lifts that to 200 and ignores `-n`; `--dry-run` prints the estimate and sends nothing. Never loop a live read.
- My listings are `wallapop --json listings` (`listing list` is the same command); the other `listing` verbs (`show`, `edit`, `sold`...) take an ITEM_ID, `create` a photo FILE. Every write is a preview until `--confirm` (spelled in full).
