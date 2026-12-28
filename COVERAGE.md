# Coverage: Wallapop web features against the CLI

Every page and operation of the Wallapop web app (es.wallapop.com) and the command that does it. The inventory is the route list of the web bundles (`docs/inventory.tsv`) plus the hand-written task commands (`wallapop --help`). Nothing on the site needs a browser.

Status words: **done** = the command exists. For a read, *proven* = it answered live (reads only, paced); for a write the command previews offline and runs with `--confirm`; **writes are not proven live**. **added now** = new on 15 Dec 2026 (unreleased), found by re-reading the current web bundle. **impossible** = no way without a browser or a person, reason given.

Counts: 368 site routes in 368 inventory rows (195 reads executable, 173 writes or context-bound reads that preview only); 20 further bundle routes are excluded as not site features (tracking, static assets, vendor helpers; the `class` column says why); 27 routes added now; 32 task commands plus `wallapop api` (every other route, one command per route).

## Pages and tasks

| Site page / task | Command | Status |
|---|---|---|
| Home feed, search, filters, categories | `search`, `categories`, `suggest`, `search-filters`, `discover-content` | done; discover-content needs location context (answers 500 bare): preview only |
| Search by photo | `search-image` | done (write-style POST, preview only) |
| Item page: detail, seller, similar items, price stats | `item`, `seller`, `item-detail-components`, `recommendations`, `statistics-item`, `users-reviews` | done, proven |
| Item page: favourite, follow seller, report, contact | `favorite`, `follow`, `report-item`, `report-user`, `create-conversation` | done, writes unproven |
| Make an offer / buy with shipping | `make-buyer-offer`, `create-buyer-delivery-request`, `bff-delivery-make-an-offer`, `bff-delivery-offer-routing`, `delivery-buyer-calculator-costs` | done; the buy flow ends in card or wallet payment (3-D Secure is a browser step: impossible without one) |
| Other user's profile and reviews | `user`, `seller`, `users-stats`, `users-reviews`, `reviews-get`, `reviews-translation` | done, proven; `users-seller-info` answers 404 for non-PRO sellers |
| Favourites and lists | `favorites`, `favorite-lists`, `favorite-list-create|add|remove|rename|delete`, `followed-users` | done |
| Saved searches and alerts | `saved-searches`, `saved-search-add`, `saved-search-delete`, `enable-saved-search-alert`, `savedsearch-hits` | done |
| Inbox, conversation, reply, archive, block, translate, read marks | `inbox`, `chat`, `reply`, `archive`, `unarchive`, `block`, `unblock`, `translate`, `unread`, `read` | done; reply is PubNub text only |
| Support chatbot, tickets | `support`, `ai-pg-chatbot`, `start-support-chat`, `ask-support-chatbot`, `create-support-ticket` | done; `support` opens the chat and sends one query (writes unproven here; the ticket route answered 500 in a manual try, the assistant opens tickets itself) |
| My listings: published, sold, reserved, on hold | `listings`, `listings --sold`, `listing show`, `listing buyers`, `search-my-catalogue` | done, proven |
| Publish / edit / delete a listing, photos | `listing create`, `listing edit`, `listing delete`, `listing photo-add`, `listing photo-delete`, `item-form-components`, `upload-draft-photo` | done, writes unproven |
| Reserve, mark sold, pause, resume, renew, bulk actions | `listing reserve|unreserve|sold|pause|resume|renew`, `reserve-items`, `activate-items`, `deactivate-items`, `bulk-delete`, `update-stock`, `update-sale-price` | done, writes unproven |
| Promote: bumps, smart bump, scheduled bumps | `bumps`, `bumps-balance`, `bump-buy`, `bump-use`, `bump-schedule`, `smartbump`, `update-smart-bump` | done; purchases need a payment method (preview only) |
| Sales and shipments as seller, tracking, cancel | `sales-ongoing`, `deliveries`, `delivery`, `ship`, `accept-seller-delivery-request`, `update-seller-delivery-request`, `delivery-cancel`, `bff-sales-as-seller` | done |
| Purchases and shipments as buyer | `deliveries --buyer`, `bff-sales-as-buyer`, `purchases`, `delivery-received`, `charge-cancel` | done |
| Disputes and claims | `dispute`, `dispute-accept`, `dispute-escalate`, `open-delivery-dispute`, `create-claim`, `claim-status`, `upload-dispute-evidence` | done, writes unproven |
| Reviews: write and pending | `review-create`, `pending-reviews`, `reviews`, `reviews-patch` | done, writes unproven; `reviews-patch` added now; `pending-reviews` checks `reviews-sales` per sale, `review-create` resolves item and chat ids to the sale |
| Wallet: balance, history, payout, top-up | `wallet`, `balance-history`, `payout`, `create-wallet-top-up`, `payments-top-ups` | done |
| Cards, bank account, Bizum, invoices, billing data, fiscal (DAC7) data | `payment-cards`, `add-payment-card`, `bank-account`, `add-payout-bank-account`, `payments-bizum-phones`, `billing-info`, `fiscal-data`, `request-invoice-document` | done; adding a card or a bank account is a browser step (Stripe, 3-D Secure): impossible without one, preview only |
| Shipping addresses, carrier offices, delivery schedule | `delivery-addresses-main`, `add-delivery-address`, `update-delivery-address`, `add-carrier-office-address`, `update-delivery-schedule` | done |
| PRO subscription, perks, loyalty, impact | `subscriptions`, `subscriptions-perks`, `subscription-edit|cancel|continue`, `loyalty`, `promotions-loyalty-campaign`, `bff-personal-impact-stats` | done; subscribing needs a card |
| Profile: photo, cover, name, location, bio | `profile-set`, `profile-image`, `profile-cover`, `profile-location`, `store-location` | done, writes unproven |
| Account: email, password, 2-step login (MFA), consents, notifications, vacation mode, account type, delete | `email-set`, `email-change`, `password-change`, `mfa-approve-post`, `mfa-reject-post`, `mfa-put`, `validate-mfa-code`, `consents-set`, `notifications-me-config`, `enable-notification`, `disable-notification`, `set-vacation-mode`, `update-account-type`, `account-delete` | done, writes unproven; MFA calls added now |
| Log in / out | `log-in`, `log-out` | login needs a browser; the session comes from the user's Chrome profile files |
| Car listings: brands, models, versions, warranty | `suggesters-cars-*`, `attributes-cars-*`, `purchasable-car-warranty-request-status`, `purchasable-car-warranty-requests-post` | done; warranty calls need a vehicle listing (preview only) |
| Wallapop real-time features: push, typing, presence |  | impossible, no use for a CLI (PubNub presence) |

Every route is a row of [docs/inventory.tsv](docs/inventory.tsv); the last column, `api`, names the command generated from the row.

## When the site changes

`wallapop --json drift --live` says the web bundle changed. This prints each method and route the new bundle calls and the inventory lacks:

```sh
python3 -I tools/fetch-bundles.py wp BUNDLE_DIR
node tools/resolve-routes.mjs wp BUNDLE_DIR > /tmp/calls.jsonl   # needs acorn
python3 -I - /tmp/calls.jsonl docs/inventory.tsv <<'EOF'
import csv, json, re, sys
norm = lambda u: re.sub(r"(?<=\w)\{\}.*$", "", re.sub(r"\{[^{}]*\}|:\w+", "{}", re.sub(r"^https?://[^/{]+/?", "", u)).split("?")[0]).strip("/")
known = {(r["method"], norm(r["route"])) for r in csv.DictReader(open(sys.argv[2]), delimiter="\t")}
calls = [r for r in map(json.loads, open(sys.argv[1])) if r.get("kind") != "lit" and r["method"] != "?"]
print(*sorted({(r["method"], norm(r["url"])) for r in calls} - known), sep="\n")
EOF
```

Add a row for each new one: `api` holds the command name when the row needs no hand-written command, and its `mode` is `live` for a read and `dry-run` for a write or a call never run.

With the bundle of 15 December 2026 it prints these 11, left out on purpose:

- `GET api/v3`: the base address, no route of its own.
- `POST api/v3/access/refresh`, `GET api/v3/instant-messaging/token`: credentials; the login code, `reply` and `read` handle them.
- `POST api/v3/users/me/online`: web presence.
- `GET api/v3/payments/c2b/stripe/customer-session/key`, `GET api/v3/payments/cards/tokenizer/information`: set-up of the payment SDKs.
- `PUT api/v3/payments/users/client_browser_info`: browser fingerprint.
- `GET api/v3/personalization/experiment`: experiment assignment.
- `GET api/v3/subscriptions/pro-awareness`, `GET api/v3/subscriptions/pro-awareness-modal`, `GET api/v3/user/bottom-bar`: flags for promotion and the navigation bar.
