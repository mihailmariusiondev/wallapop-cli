# Changelog

## Unreleased

- The code is a package, `wallapop_cli/`, not one file; the commands are the same.
- The Chrome profile's cookies are read by `cli-session` (which pins `yt-dlp`); an expired cookie in Chrome now reads as missing, not expired.
- Every live request is added to the shared request count of `cli-session` (0.2.0) and waits there when a cap is set and full; previews are not counted.
- Add `ship REQUEST_ID --reject` (reject a sale request) and `listing edit ITEM_ID --no-shipping` (turn shipping off on a listing); both preview until `--confirm`.
- A settings or cool-down file that cannot be read is said on stderr instead of passing in silence.
- What was only in the agent skill is in `--help` (`wallapop --help`, `wallapop edit --help`, `wallapop review-create --help`).
- Add `ship REQUEST_ID`: how a sale can be sent (drop-off mode, carrier, my cost, limits). `--mode POST_OFFICE|HOME_PICKUP|CLICK_AND_COLLECT` chooses one and sends the web's own request; preview until `--confirm`. The example of `accept-seller-delivery-request` had `CARRIER_OFFICE`, a value the site does not take there.
- An action of the shipment tracking may bring an icon (the button of the label does): it is no longer reported as drift.
- `search` goes on past an empty page while the site gives a cursor, up to 20 requests (200 with `--all`): in its default order (`newest`) it stopped at the first one and said 0 results with matches further on.
- `docs/fixtures/` keeps what something uses: 91 saved answers of reads that nothing replays and 92 examples with no established input are gone, 35 more keep only their request parameters, and the lists of the rest are cut to 2 rows plus every row with a new key. The samples stay in the git history.
- The scripts and lists that rebuilt the inventory are gone: `docs/routes.jsonl`, `docs/actions.tsv`, `docs/contracts.tsv`, `docs/endpoints.txt`, `docs/live-evidence.tsv`, `scripts/removed-commands.tsv`, `scripts/build-response-schemas.py`, `tools/inventory.py` and `tools/probe-contracts.py`. `docs/COVERAGE.md` is now part of `COVERAGE.md`, which also says how to find new routes. The commands are the same; `wallapop api --help` lists some in another order.
- Breaking for scripts: the JSON of offline `drift` loses `fixtures` and `unreadable_fixtures`. In `docs/inventory.tsv` the last column is `api`, the name of the command generated from that row, in place of `fixture`.
- `pending-reviews --dry-run` sends nothing and prints the estimate, with or without `--all`; it sent every read (13 requests with 5 sales). So do `chats`, `inbox` and `seller` (12 requests by default: 10 listing pages at most, the profile and the review summary). The estimate's note no longer says "one row per page", which was not true of every command.
- `chats --all` and `inbox --all` read every page, up to 200 requests; they accepted the flag and read one. Without `--all` nothing changes: one page of `-n` chats.
- A KEY given twice in `--header` (upper and lower case count as the same), `--form`, `--file` or `profile-set --field` is a usage error (exit 2); only the last value was sent, without a word.
- The README says how to install a copy that may reach Wallapop (mise) and what a `pip install .` copy can do. The `wallapop` file is no longer a standalone uv script: its header lacked `cli-session`, so it did not start, and a lone copy is refused by the installed-copy check anyway.
- A repeated `--param` sends every value (`search` and the endpoint reads kept only the last one).
- `--fields id api NAME` works; the value of `--fields` was taken for the command.
- In text mode a list that is cut says so in one line on stderr, with the way to the rest (`--cursor TOKEN`, a larger `-n`, or the site's next page). `search` no longer ends its count with "(more: --cursor)", and `pending-reviews` names `--all` when sales were left unchecked. `--json` is unchanged.
- The help of `photo-add --order` no longer promises that 0 is the main photo: on the site it was not. Reorder with the full update of `edit`.
- `listing sold ITEM_ID --buyer USER_ID` (and `sold`) records an in-person sale to that user, as the web does when a buyer is picked (`POST /api/v3/sales`, type `F2F`, in place of "sold outside"), and prints the `sale_id` for `review-create`. Preview until `--confirm`.
- `pending-reviews --all` exists: it reads the next pages of the sales lists back to `--days` and checks up to 98 sales (first page and 8 without it). The help named it and the parser refused it. `review-create` also finds a sale of a later page.
- A missing, null or empty optional response field is no longer a warning (`inbox` printed seven on a normal read). A wrong type still warns and a required field still fails; `--strict-drift` reports absences too.
- `dispute` on a dispute link without an id is `drift` (exit 4) naming it, not an unexplained `local_error`.
- A block that says `Retry-After: 0` (or a date already past) still starts a cool-down of one minute at least (it was one second).
- Messages, titles and descriptions are printed as written, also in `--json item`: "card: 128GB" came out as "card: [REDACTED]". Tokens and session values stay hidden.
- `pending-reviews` says `truncated` when the site has more sales of those days than its first page. `--fields` works on `inbox` and `chat`.
- A 429, a challenge or a 403 with a block page or text halts for an hour when it brings no `Retry-After` (it was 5 minutes for 429, 1 for the others). The API's own 403, an ordinary refusal, still halts for 60 s. A 401 challenge on a message is unconfirmed, exit 6. A 404 is no longer `retryable`.
- One warning per field, with its count, instead of one per row. `version.json` is read once a day.
- Usage errors (exit 2) instead of a preview: an empty id or one with a space or `? # % /`, `listing edit --price` at 0, below or `nan`, `reply` and `read` without the PubNub keys, and `--data` on a command that ignored it. `--json api --help` no longer masks the help of 9 commands.

- A write answered with HTTP 403 is exit 6 like one answered with 429 or a challenge (it was exit 5, `write_happened: false`): the change may have been applied. The cool-down is still stored. The 403 of pause and resume, known to be a refusal, stays exit 5, and so does a cool-down that was already running (nothing was sent).
- Only the expected answer counts as a done write: an HTTP 200 with the challenge header or a JSON error is unconfirmed, and so is a 403 block page on pause or resume. Once a write left, whatever stops the command is exit 6: a bug, a failing `--fields`, Ctrl+C, SIGTERM. The interrupts print the JSON envelope too (exit 1 when nothing was written).
- `reviews` says `truncated` and gives `next_cursor` until a page comes empty; `--cursor` is `--page`.
- Exit 6 is `outcome: "unconfirmed"`, `error.code: "upstream"`, `write_happened: "unknown"` (they were `write_unverified`, `write_unverified` and `null`).
- A session renewed from Chrome must belong to the account of the saved one (the id inside the API bearer), else exit 3 and the saved session stays. Delete the cookie file to switch accounts on purpose. A folder that cannot be written only prints a note.
- Every list has `truncated` and `next_cursor` beside `data`; `inbox`, `chat` and `seller` carry them inside it.
- `cli-session` pin moved: a usage error suggests a word only when it is one slip away.
- An HTML page with HTTP 200 as the answer to a write is `write_unverified`; it counted as done. An unclear last write is no longer hidden by an earlier one that landed (`support`).
- `offer --accept`, `--decline` and `--counter` need `--offer-id`, the offer you read. Before, they looked up the newest offer of the chat at execution, so one that arrived in between was the one answered.
- Exit 6 (was 4) for `write_unverified`, a write that was sent and may have landed. `error.write_happened` stays `null`.
- Add `offer CONVERSATION_ID` (or `--offer-id ID`): a buyer's offer in a chat with its price, state and the actions the site offers. The id comes from the offer message's button, as in the seller's web chat (delivery chat details answer NO_ACTION to the seller and stay the fallback). `--accept`, `--decline` (`PATCH offers/ID/status` ACCEPTED or DECLINED) and `--counter EUR` (`PATCH offers/ID/offer-price`, the web's counter-offer) are writes: they preview offline unless `--confirm`. `chat` rows of system messages carry their other fields under `extra`.
- Live requests are refused outside a mise install (`cli-session`'s installed-copy check runs in the request pacer, which every network call goes through). New dependency `cli-session`.

- Fix `listing edit` (and its full-update body): Wallapop now answers HTTP 400 with an empty body when `delivery.max_weight_kg` is the string the edit view returns (`"20.0"`); the body now carries the number the web app sends (`20`). Any 4xx/5xx now prints Wallapop's redacted answer (500 characters), and an empty one says so with the status and the response headers that can explain it (content type and length, `Retry-After`, `X-*` trace/error/request ids, `Server`, `CF-Ray`; never `Set-Cookie`).
- Add `support "QUERY" [--chat CHAT_ID]`: opens Wallapop's support chat (`GET ai-pg/chatbot?platform=WEB`, which creates the chat), sends the query (`POST .../message/query`) and prints the reply; a write, so it previews unless `--confirm`. Wallapop's text limits are checked offline (exit 2, nothing sent): query 1-255, ticket subject 1-30, ticket description 60-240 (also for `ask-support-chatbot` and `create-support-ticket` bodies). The `ai-pg-chatbot` GET is no longer a browser-only navigation: it runs with `--confirm`.
- `pending-reviews` lists the sales I still have to review, as seller and buyer, with `sale_id`, item, counterpart and type (it read the legacy `api/v3/user/items/review`, which stays empty for the web's review prompts; it now checks `reviews-sales` of each sale of the last `--days`, default 30). `review-create` takes that sale id, or the item or chat id of the sale, and refuses any other id (for example a delivery request id, which Wallapop answered with HTTP 409 "sale not found") with a hint to `pending-reviews`; its preview now reads the sales lists.
- Cap the page walks at 20 requests per run (`search`, `user-items`, `favorites`, `listings`, `seller`), 200 with the new `--all` (which ignores `--limit`); the run stops with `next_cursor`. `--dry-run` on those commands prints the estimated request count and sends nothing. The page size stays the server's own; no capture records the web's.
- Add the 27 routes the current web bundle calls and the inventory lacked: user stats, seller info and reviews of any user, one review (read, translation, edit), the home discover feed, item-detail components, recommendations, the delivery bundle of a seller, offer routing, subscription type, ads configuration, loyalty campaign, MFA approve/reject, personalization, the price-suggestion dismissal and the purchasable charge/info/car-warranty calls (`wallapop api --help`). `COVERAGE.md` lists every site page against its command.
- A missing or refused session is replaced once, by itself, from the user's Chrome profile files (no browser, no CDP) and the login repeats; the User-Agent is the user's own Chrome (`WALLAPOP_USER_AGENT` overrides); the login hint says to open Wallapop once in the user's Chrome.
- The session renews by use. Each login keeps the fresh 30-day session cookie the website returns in the cookie file (`WALLAPOP_COOKIE_FILE`, default `$XDG_DATA_HOME/wallapop-cli/cookies.txt`, 0600; first run copies Chrome's cookies there), so Chrome is only the one-time bootstrap and a session used at least monthly never expires. A password login is not done over plain HTTP: Wallapop's login page needs a browser.
- Add `dispute REQUEST_ID` (a buyer's dispute on one of my shipments: status, claim, return parcel and deadline), `dispute-accept DISPUTE_ID` and `dispute-escalate DISPUTE_ID REASON`. Accept a null `analytics` in transaction-tracking actions.
- Report a write answered with HTTP 429 or a challenge as `write_unverified`, exit 4 (cool-down still stored), never as `halted` with `write_happened: false`. A PubNub 403 on a publish, which Wallapop's web app counts as sent, is `write_unverified` with no cool-down.
- Add offline and paced live self-tests for read tasks, with automatic ID discovery.
- Validate recorded read schemas during normal use. Required-field drift exits 4 and names the command and field. Optional changes warn by default. The explicit flag is now `--soft-drift`. Use `--strict-drift` to fail on optional changes too.
- Check Wallapop PRO eligibility before listing pause. Ineligible accounts receive `not_available` before any write. Listing resume uses the native activation request and explains an HTTP 403.
- Accept an omitted search section title represented by JSON null. Stop automatic pagination at an empty page and preserve its continuation cursor.
- Renew the in-process API bearer using its expiry claim. Space requests from the end of the preceding call and support a higher minimum gap for verification.

- `listings` and `pending-reviews` return their rows directly in `data` (was `data.data`). `chats`, `chat` and `unread` are byte-identical (checked against 2.1.0 on the fixtures with the exact invocations of existing scripts).
- Breaking change: removed 14 command names from both the advanced and legacy entry points. Transport and interface commands removed: `auth-federated-session`, `auth-session`, `bottom-bar`, `mark-online`, `message-token`, `personalization-experiment`, `pro-awareness`, `refresh-access-token`, `register-device`, `subscriptions-pro-awareness-modal` and `update-payment-browser-info`. Use `doctor --live` to check the website session.
- Removed the payment SDK setup commands `payments-c2b-stripe-customer-session-key` and `payments-cards-tokenizer-information` from both entry points.
- Use `listings --sold` in place of the duplicate `user-items-sold`. The output and paging arguments are identical.
- `listing edit` and the two-argument `reply` preview offline. The preview marks fields resolved from Wallapop at execution with `data.deferred`.

## 2.1.0 (2026-11-29)

- Task layer as the front door: `wallapop --help` lists only task commands grouped by job (start, find and buy, chats, my listings, sales and shipping).
- New task commands: `inbox` (chats plus the unread counter, `role` seller or buyer), `seller USER_ID`, `pending-reviews`, and the `listing` group (`show`, `buyers`, `edit --price/--title/--description`, `reserve`, `unreserve`, `sold`, `pause`, `resume`, `renew`, `delete`, `photo-add`, `photo-delete`, `create`).
- `reply CONVERSATION_ID "TEXT"` reads the chat and your profile for the channel and both users; the five-argument form still works.
- `listings --sold` and `deliveries --buyer`.
- Advanced layer: `wallapop api --help` lists every endpoint command; `wallapop api NAME` runs one. Every old command name still works at the top level.
- Agent eval in `evals/` (task list, runner, results). MIT licence, security policy.

## 2.0.0 (2026-11-28)

- Family contract: JSON envelope v2, documented exit table, every write previews unless `--confirm`, shared request pacing and cool-down on 403/429/challenge, offline `doctor` and `drift`, packaging and offline test suite.
