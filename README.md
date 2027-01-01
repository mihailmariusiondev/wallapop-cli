# wallapop

A command-line tool for Wallapop, made for agents and scripts: search, your listings, chats, sales and shipping through the web app's own API, with the session of a Chrome profile where you are logged in. Every change only previews until you add `--confirm`. Version 2.1.0 ([changelog](CHANGELOG.md)), MIT licence.

> Unofficial tool, not affiliated with or endorsed by Wallapop. It talks to the site's own web API, on your own account.

## Install

Requests to Wallapop leave only from a copy that [mise](https://mise.jdx.dev) installed in its default folder (`~/.local/share/mise`). mise needs `uv` or `pipx` for it:

```sh
mise use -g "pipx:git+https://github.com/mihailmariusiondev/wallapop-cli.git"
wallapop doctor
```

Then sign in to es.wallapop.com in your Chrome; `doctor` says whether the session is found.

Any other install, with Python 3.11 or later, runs what sends nothing: the help, the previews, `doctor`, `drift` and `selftest`. From such a copy a command that needs the site is refused before its first request.

```sh
git clone https://github.com/mihailmariusiondev/wallapop-cli.git && cd wallapop-cli
python3 -m pip install .
```

Use a virtual environment if your system manages its Python installation.

## Task commands (start here)

Use `wallapop COMMAND --help` for the full options for each command.

```text
usage: wallapop [-h] [--json] [--confirm] [--soft-drift] [--strict-drift]
                [--fields A,B] [--dry-run] [--version]
                COMMAND ...

Wallapop for agents and scripts: the web app's own API with your logged-in session.

Start:
  doctor [--live]
      check setup and session offline (--live: one request)
  me
      my profile and account ID
  wallet
      my wallet balance

Find and buy:
  search [WORDS] [--min-price N] [--max-price N] [--category ID] [--condition C] [--distance-km N] [--shipping] [--order newest|most_relevance|price_low_to_high|price_high_to_low|closest] [-n N]
      search all listings
  item ITEM_ID
      any listing's detail: description, price, seller, photos, modified_date
  seller USER_ID [-n N]
      a seller's profile, review summary and newest listings
  categories
      category tree with IDs
  favorites [-n N]
      items I favourited
  favorite ITEM_ID [--clear]
      favourite an item (--clear removes it)
  saved-searches
      my saved search alerts
  saved-search-add WORDS
      save a search alert
  saved-search-delete SEARCH_ID
      delete a saved search

Chats:
  inbox [--unread] [-n N]
      my chats with the unread counter; role = seller (my listing) or buyer; ids for chat/reply
  chat CONVERSATION_ID [-n N]
      read a conversation by ID; omit -n unless a message count is requested
  offer CONVERSATION_ID | --offer-id ID [--accept|--decline|--counter EUR]
      a buyer's offer in a chat: price, status, actions; accept, decline or counter the one you read
  unread
      unread message counter only
  reply CONVERSATION_ID "TEXT"
      send one message, max 300 chars (quote the text)
  support "QUERY" [--chat CHAT_ID]
      ask Wallapop support's chat (max 255 chars) and print the reply; ticket subject 1-30 and description 60-240 chars
  archive|unarchive CONVERSATION_ID
      archive or restore a chat
  block|unblock USER_ID
      block a user (USER_ID = inbox with_id)

My listings:
  listings [--sold] [-n N]
      list my active listings; use listings --sold for sold listings
  listing show ITEM_ID
      detail plus views and favourites
  listing buyers ITEM_ID
      see who asked about this listing
  listing edit ITEM_ID [--price EUR] [--title T] [--description D] [--no-shipping]
      change a listing's price, title or description, or turn its shipping off; offline preview
  listing reserve|unreserve ITEM_ID
      preview with listing reserve ITEM_ID or listing unreserve ITEM_ID
  listing sold ITEM_ID [--buyer USER_ID]
      mark sold outside Wallapop; --buyer: record an in-person sale to that user, to review it later
  listing pause|resume ITEM_ID
      pause with Wallapop PRO or resume an eligible on-hold listing
  listing renew ITEM_ID
      renew an expired listing
  listing delete ITEM_ID
      delete it
  listing photo-add ITEM_ID FILE --order N
      add a photo
  listing photo-delete ITEM_ID PICTURE_ID
      remove a photo
  listing create FILE --data JSON
      publish a new listing from the complete item JSON

Sales and shipping:
  sales-ongoing
      ongoing sale requests
  deliveries [--buyer]
      ongoing shipments I send as seller; --buyer: the ones I am receiving as buyer
  delivery REQUEST_ID [--by transaction]
      tracking of one shipment
  ship REQUEST_ID [--mode MODE | --reject]
      how a sale can be sent; --mode chooses one: accepts the sale and creates its label; --reject refuses it
  dispute REQUEST_ID
      a buyer's dispute: status, claim, return deadline
  dispute-accept DISPUTE_ID
      accept it (agree to the return)
  dispute-escalate DISPUTE_ID "REASON"
      contest it, Wallapop decides (60-1000 chars)
  reviews [--user USER_ID]
      reviews I received, or another user's
  pending-reviews [--days N] [--all]
      sales I still have to review, with their SALE_ID
  review-create SALE_ID --stars 1-5 [--comment T]
      review the other party; SALE_ID from pending-reviews (an item or chat id of the sale also works)

Maintenance:
  drift [--live]
      has the site changed since the saved fixtures
  selftest [--live]
      check all read tasks with fixtures or with the live site

Start with `wallapop --json doctor` (offline). Never try a login to find out: the session renews by use and lapses after a month unused; with
data.next_step set, the user signs in at es.wallapop.com in that Chrome.

Writes (reply, listing edit/reserve/sold/delete, favorite, block, review-create...) only preview: add --confirm to execute.
Add it only to the exact preview the user approved (each further message too). Exit 6: read the item or chat back, never resend.
Exit 5: wait out the cool-down (doctor shows it), never loop. pending-reviews: add --all when `unchecked` is above 0 or `truncated`.
A run sends at most 20 requests and answers next_cursor (--cursor resumes); --all lifts it to 200 and ignores -n; never loop a live read.
In a pipe use `set -o pipefail`, and never cut --json with head: use -n.
Advanced commands (376): `wallapop api --help`; run one as `wallapop api NAME` (or plain `wallapop NAME`). Arguments: `wallapop COMMAND --help`.

positional arguments:
  COMMAND

options:
  -h, --help      show this help message and exit
  --json          machine output: {"schema_version":2,"ok":true,"outcome":"ok|
                  preview","exit_code":0,"data":..,"error":null}, and
                  "truncated" and "next_cursor" with a list; errors {"ok":fals
                  e,"outcome":SLUG,"exit_code":N,"data":null,"error":{code:SLU
                  G,message,retryable,write_happened,writes,next_step,http,hin
                  t}}; accepted before or after the command
  --confirm       execute writes; without it every non-GET only previews
                  offline (method, URL, body)
  --soft-drift    warn about optional response fields (default, overrides
                  --strict-drift)
  --strict-drift  fail on optional response changes as well as required
                  changes
  --fields A,B    keep only these keys of each row of a list result (for
                  example id,title,price)
  --dry-run       explicit preview (the default); wins over --confirm
  --version       show program's version number and exit

Exit codes: 0 ok or offline preview; 1 local failure (bad local input, unexpected response shape); 2 usage; 3 authentication: no session or an expired one; 4 upstream unavailable or rejected; 5 blocked: HTTP 403/429 or browser challenge; cool-down stored, every later command halts; 6 a write that may have landed (unconfirmed: read it back, never retry). Every write previews offline unless --confirm (abbreviated flags are rejected). Pagination: -n/--limit N where listed, --cursor TOKEN (= next_cursor of the previous page); a run sends at most 20 requests, 200 with --all (which ignores --limit); --dry-run prints the estimate.
```

```bash
wallapop --json doctor
wallapop --json search "bicicleta" --max-price 80 -n 5
wallapop --json inbox --unread
wallapop --json chat CONVERSATION_ID -n 20
wallapop --json reply CONVERSATION_ID "hola, sigue disponible"     # preview; add --confirm to send
wallapop --json listing show ITEM_ID
wallapop --json listing edit ITEM_ID --price 45                  # offline preview of requested changes
wallapop --json listing reserve ITEM_ID                          # preview
```

## Advanced commands

`wallapop api --help` lists the advanced commands, and `wallapop api NAME ...` runs one. Retained names still work directly as `wallapop NAME ...`. `chats`, `chat` and `unread` keep their JSON layout. Use `wallapop listings --sold` to read sold listings. See the [route and command map](docs/inventory.tsv), [coverage notes](COVERAGE.md) and [removed commands](CHANGELOG.md#unreleased).

## Configuration

Every setting is read in this order: the environment variable, then the optional file `${XDG_CONFIG_HOME:-~/.config}/<tool>/config`, then the generic default. That file holds non-secret settings only, one `KEY=VALUE` per line (`#` starts a comment, surrounding quotes are dropped). Secrets come only from the environment, or from the file a `<TOOL>_ENV_FILE` setting names (that pointer may itself sit in the config file). A process started with a bare environment (a service, a scheduler, an agent gateway) therefore still finds your setup.

See [config.example](config.example). Here `<tool>` is `wallapop-cli`; none is required when the default Chrome profile holds the session. No secret variables: the session is that profile's cookies (copied once into the cookie jar `WALLAPOP_COOKIE_FILE`, which then renews itself).

| Variable | Default | Meaning |
|---|---|---|
| `WALLAPOP_CHROME_PROFILE` | `~/.config/google-chrome` | Chrome user-data directory whose cookies hold the Wallapop session |
| `WALLAPOP_COOKIE_FILE` | `$XDG_DATA_HOME/wallapop-cli/cookies.txt` | Netscape cookie jar (0600); used instead of Chrome once it exists. Every login rewrites its session cookie with the renewed one (30 days). A session that is missing or refused is replaced once, by itself, from the user's Chrome profile files (no browser is started), then the login repeats |
| `WALLAPOP_USER_AGENT` | the user's own Chrome (version from its profile) | User-Agent of every request |
| `WALLAPOP_STATE_DIR` | `~/.local/state/wallapop-cli` | shared request clock, cool-down and last web version |
| `WALLAPOP_MIN_REQUEST_GAP` | `1` | minimum seconds between requests (1–60); `selftest --live` uses at least 10 |
| `WALLAPOP_BROWSER_CMD` | unset | command that starts your Chrome, only shown in the login hint |

## Session and output

If the session has expired the CLI re-reads that Chrome profile's files once by itself, and takes the session only when it belongs to the same account as before (the account id of the API bearer, kept in `WALLAPOP_COOKIE_FILE`.account; delete the cookie file to switch accounts on purpose); if the profile holds no newer session (exit 3), open es.wallapop.com once in that Chrome, logged in. `doctor --live` checks the website session with one read. Other API commands obtain a fresh API bearer as transport setup. Wallapop issued a bearer with 300 seconds between its `iat` and `exp` claims in the live check. A long-running command reads the actual expiry and asks the same federated endpoint for a replacement before expiry. Bearers stay in memory. When Chrome’s underlying session expires, sign in again in the configured profile.

`--json`, `--confirm` and `--dry-run` work before or after the command. Family envelope: `{schema_version, ok, outcome, exit_code, data, error}`, plus `truncated` and `next_cursor` beside a `data` that is a list (`inbox`, `chat` and `seller` carry them inside `data`) and `dry_run` on previews. `truncated` is true when more rows exist; `next_cursor` is null when the list cannot be resumed. `error` is null on success, otherwise `{code, message, retryable, write_happened, next_step}` plus `http` and `hint`; `code` is the outcome slug (`local_error`, `usage`, `auth`, `upstream_error`, `halted`; exit 6 has outcome `unconfirmed` and code `upstream`) and `data` is null. `write_happened` is `"unknown"` (a write was sent and its result is unknown, even if an earlier one landed), `true` (an earlier write landed and the last one was refused) or `false`; `writes[]` lists every write request of the run with its own `landed` value, so a later failure never hides an earlier landed write. Usage errors use the same envelope. `schema_version` is the family contract version, 2 in every CLI (1 had `error.code` equal to the exit code and no `data` or `error` key on some envelopes); a CLI bumps it only when it removes or retypes a documented key, new keys never bump. Callers read `ok`, `outcome`, `exit_code` and ignore unknown keys.

| Exit | Meaning |
|---|---|
| 0 | success or offline preview |
| 1 | local failure (bad local input, unexpected response shape) |
| 2 | usage (abbreviated flags such as `--conf` are rejected) |
| 3 | authentication (no or expired session) |
| 4 | upstream unavailable or rejected, or `drift` naming a changed response field |
| 5 | blocked: HTTP 403 or 429 or a Cloudflare challenge, on any request that is not a write, including the session bootstrap; the cool-down halts every later command |
| 6 | `unconfirmed`: a write was sent and then got a 5xx, 408, network error, timeout, interrupt, HTML page or JSON error, or a 403, 429 or challenge (the cool-down is still stored; the 403 of pause and resume is a known refusal, exit 5), or a PubNub 403 (Wallapop's web app counts that as sent; no cool-down), so it may have landed (read it back, never retry) |

This table dates from 28 November 2026. Before it, 1 covered network and upstream errors and halts; `doctor --json` carries the table in `data.exit_codes`.

Some commands format the result for humans or existing consumers. The saved fixtures of the task reads hold the upstream response with private values redacted and lists cut to a few rows. `search`, `user-items`, `favorites` and `listings` take `-n/--limit` (1-500; whole server pages until at least N rows or an empty page, so the result can exceed N) and `--cursor`; a run stops after 20 requests (like 20 scrolls of the page) and returns `next_cursor` to resume, `--all` lifts it to 200 requests and ignores `--limit`, `--dry-run` prints the estimated request count and sends nothing (also on `chats`, `inbox`, `pending-reviews` and `seller`); `--amount`, `--count` and `--max` are aliases of `--limit`, `--fields id,title` keeps only those keys of each row of a list result, and `listing list` is another name for `listings`. In text mode a cut list says so in one line on stderr, with the way to the rest. A usage error names the bad word as typed and `error.hint` carries the corrected command (`listings --sol` suggests `--sold`); `chats -n` and `inbox -n` are the page size (one page, or every page up to 200 requests with `--all`) and `chat -n` the message count. `listings` and `pending-reviews` return the rows directly in `data` (until 2.1.0 they were nested as `data.data[]`). `chats` and `chat` keep a stable JSON layout.

## Doctor, pacing and halts

`wallapop --json doctor` never touches the network or tries to log in. `doctor --live` makes exactly one request, a GET of the website's session endpoint (`es.wallapop.com/api/auth/session`) with the profile's cookies, with no redirect followed, and adds `data.api` (`state: accepted`); a session Wallapop does not accept is renewed once from Chrome (a login) and else exits 3, 403/429/challenge exits 5. It reports the version, the exit table, `auth_source` (`config` for the export file, `chrome-session` for the Chrome profile, `none` when no session cookie is found), the credential names it reads (never values), the last web version seen, the cookie source (export file or Chrome profile and its cookie database), whether the session cookie is present, expired or missing (read from the cookie store, expiry converted from Chrome's own format), the state directory, any active cool-down, and a `next_step` when you must log in again (`log in to es.wallapop.com in the Chrome profile at WALLAPOP_CHROME_PROFILE`, plus `WALLAPOP_BROWSER_CMD` when set).

Every request waits for the configured minimum plus up to one random second after the previous one finishes, on a clock shared by all processes (`WALLAPOP_STATE_DIR`). The clock's `flock` is held through the request, and the cool-down is checked while holding it, so queued processes never overlap or slip past a fresh halt. HTTP 429 or 403 or a Cloudflare challenge, on the session bootstrap, an API call or a PubNub publish (except a plain PubNub 403, see exit 6), stops the command with exit 5 (exit 6 `unconfirmed` when it answers a write that may have landed) and stores the full `Retry-After` (seconds or HTTP date, 60 s at least; default 3600 s for 429, challenges and a 403 with a block page or text, 60 s for a plain API 403; no cap, the error and `doctor` show the end time) as the cool-down. Nothing is retried, writes never follow redirects and are never replayed.

PubNub keys: `reply` and `read` publish through PubNub with the publish and subscribe keys the Wallapop web bundle ships to every browser (public client keys, set in the config); the per-user auth token is fetched only when executing. If Wallapop rotates them, take the new pair from the bundle.

The session bootstrap first reads the public `https://web-static.wallapop.com/version.json` (the file the web app polls) and sends its version without dots as `X-AppVersion` (8.3288.0 gives `832880`), as the web bundle does; a live `reply` uses the same value as PubNub `app_version`. The version seen is stored in the state directory.

`wallapop --json drift` is offline: it compares `docs/inventory.tsv` with the parser (every mapped command exists and every command except `doctor`/`drift` is mapped); any mismatch is `data.drift: true`, and an inventory with nothing to check is exit 1. `wallapop --json drift --live` makes two unauthenticated GETs (no login): it compares the live web version and bundle id (`appId` of version.json) with the last one seen, and the key shape of the public `categories` read with `docs/fixtures/categories.json` (keys masked at capture are skipped). `data.drift` is true when the version or bundle changed, version.json lost its version or a fixture key disappeared (a changed page is drift, not an upstream error); update the inventory then ([how](COVERAGE.md#when-the-site-changes)).

## Read checks

`wallapop selftest` exercises the task reads against the packaged fixtures with no network. `wallapop selftest --live` runs them sequentially with the authenticated session, discovers item, seller, conversation, listing and shipping request IDs itself, and lists the result per command. A dependent check is `n.a.` when its discovery read succeeds with no matching records. The report only contains statuses and reasons. A failure makes the command exit nonzero. Add `--json` for the same rows in the v2 envelope.

Reads with a recorded shape in [docs/response-schemas.json](docs/response-schemas.json) validate the response before rendering it, including paged tasks and individual reads in composite commands. A missing, null or wrong-type required field exits 4 with `outcome: "drift"` and names the command and JSON field path. A known optional field of another type keeps the data and adds a warning by default; one that is missing, null or empty is normal and says nothing (so a renamed optional field only shows under `--strict-drift`). New keys are accepted. Use `--strict-drift` to fail on optional changes too, absences included, or `--soft-drift` to explicitly retain the default.

## Endpoint commands by area

- Profile details use `me`, `me-stats` and `me-extra-info`. Public profiles use `user`, `user-reviews` (review summary) and `user-items`.
- Active listings use `listings`, sold listings use `listings --sold`, and counters use `counters ITEM_ID`. `reviews` reads my received reviews (`--user USER_ID` for another account; it looks up my ID with one `/users/me` read) and `user-items-review` is the legacy review list, always empty now. `pending-reviews [--days N] [--all]` lists my sales and purchases still waiting for my review (checks `reviews-sales` for each sale of the last N days: the first page of each sales list and 8 sales a run; `--all` follows the next pages and checks 98; `unchecked` counts the rest and `truncated` says more exist). Its `sale_id` is the SALE_ID of `review-create SALE_ID --stars N`; the delivery request ID of `delivery` or `dispute` is not a sale ID, and `review-create` also takes the item ID or chat ID of the sale and refuses any other ID with this hint. The sale ID is also the `id` of the rows of `bff-sales-as-seller` and `bff-sales-as-buyer`.
- The listing wizard uses `upload-next-step`, `upload-draft-photo`, `item-form-components` and `create-item`. `item-edit` and `item-form-components` provide inputs for the full replacement sent by `edit ITEM_ID --data JSON`. `photo-add` needs an explicit `--order`, but `--order 0` does not make the photo the main one: to reorder, send `edit` with the IDs in the new order in `pictures` (`listing edit` keeps the current order).
- Seller shipments use `deliveries` and buyer shipments use `bff-delivery-deliveries-ongoing-as-buyer`. Use `delivery REQUEST_ID` or `delivery TRANSACTION_ID --by transaction` for tracking details.
- Archived chats use `bff-messaging-archived`. `translate --data JSON` takes the conversation ID and message IDs and timestamps shown in `docs/fixtures/translate.json`. `reply CONVERSATION_ID "TEXT"` previews one message of up to 300 characters offline. On execution it reads the chat and `me` for the channel and participants. The older `reply CONVERSATION_ID CHANNEL FROM_USER TO_USER TEXT` skips those reads. Sending needs `--confirm`; read the conversation separately to verify delivery. `support "QUERY"` writes to Wallapop support instead: it opens the support chat (`ai-pg-chatbot`) and sends the query of up to 255 characters, printing the reply; `--chat CHAT_ID` continues an open chat. The ticket limits (subject 1-30, description 60-240 characters) are checked offline on `create-support-ticket --data` too.
- `password-change --password-stdin` reads the current and the new password from stdin, one per line; passwords are never arguments and previews mask them.
- `reserve`, `favorite` and `follow` accept `--clear` to send the inverse boolean to the same endpoint. `sold` marks a listing sold outside Wallapop; with `--buyer USER_ID` (an id of `listing buyers ITEM_ID`) it records the web's in-person sale to that user instead, so both sides can be reviewed (`record-in-person-sale` is the same request by hand).

## Writes preview until `--confirm`

Every write (`delete`, `sold`, `reserve`, `deactivate`, `edit`, photos, `create-item`, favourite lists, saved searches, `reply`, `read`, `block`, `follow`, `review-create`, `delivery-*`, bumps, payments, profile changes and every generated write) prints its method, URL and body offline and sends nothing, with `outcome: "preview"` and `data.requests[]` in JSON. A preview needs no session and makes no request. `listing edit` and the two-argument `reply` show the requested changes or message and mark the fields resolved at execution in `data.deferred`. To preview a fully specified request, supply the complete body to `api edit` or use the five-argument `reply`. Only an explicit `--confirm` sends it. `--dry-run` is an alias of the default preview and wins over `--confirm`. Read commands still read.

`listing pause` uses the Wallapop PRO catalogue action. On execution it checks the account first and returns exit 4 `not_available` with “not available for this account” if the profile lacks PRO eligibility. `listing resume` uses the web action for listings on hold, subject to Wallapop eligibility. The web sends `PUT /api/v3/items/ITEM_ID/inactivate` or `/activate` with an empty JSON object. If Wallapop refuses either write with HTTP 403, the CLI reports that the action is unavailable for the account or listing and stores the usual cooldown. Both commands preview offline.

Generated actions (column `api` of `docs/inventory.tsv`) whose mode there is `live` are reads even when their HTTP method is not GET: 7 POST queries (catalogue search, category suggester, delivery cost calculator, purchasable add-ons, chat translation, item form components, favourite-list recommendations) and 3 HEAD existence checks. They run without `--confirm`. Browser-navigation GETs (payment and 3-D Secure start, sign-out, support SSO and Stripe setup intents) only ever preview; `--confirm` on them is a usage error. `ai-pg-chatbot` (GET) opens a support chat on the account, so it is a write too (use `support`). Every other generated action is a write: its mode `dry-run` there means it was never executed during verification, not that it cannot run; it previews like every write and executes with `--confirm` (help: `[write, never run in verification: previews unless --confirm]`). Generated actions take path IDs in route order, repeated `--param KEY=VALUE` and `--header KEY=VALUE`, plus `--data JSON` (or `--data-stdin`), or `--form KEY=VALUE` and `--file FIELD=PATH` for form requests. `docs/fixtures/NAME.json`, where there is one, shows the inputs that were established.

Secrets never go in process arguments: a command whose `--data`, `--header`, `--param`, `--field` or `--form` carries a secret-looking key (password, token, authorization, cookie, secret, card, cvv, iban, api_key, at any JSON depth) or a bearer/JWT value is refused with exit 2 before anything is built. Pipe such a body with `--data-stdin` (`edit`, `create-item`, the `--data` bumps/payments/profile writes and every generated write accept it); auth headers come from the session; passwords go through `password-change --password-stdin`.

The verification run executed reads only. The examples marked **not executed by rule** show requests prepared offline with placeholder values.

## Tests and packaging

Run `uv run --locked --group dev pytest` for the offline suite with sockets blocked.

## Public keys

`reply` and `read` need the PubNub keys of Wallapop's web client (`WALLAPOP_PUBNUB_PUB`, `WALLAPOP_PUBNUB_SUB` in the config); they are visible in the site's JS bundle.

## Troubleshooting

- Exit 3 `auth`: no session cookie in `WALLAPOP_COOKIE_FILE` or `WALLAPOP_CHROME_PROFILE`, or the session lapsed after a month unused; open es.wallapop.com once in the user's Chrome, logged in (the CLI re-copies the session from its files by itself). A password login over HTTP does not exist: the login page needs a browser.
- Exit 5 `halted`: Wallapop sent 403/429 or a challenge; wait until the time in the error (`doctor` shows it). Do not delete the `halt` file to force a retry.
- Exit 6 `unconfirmed`: a write may have landed; read the item or chat back, never resend.
