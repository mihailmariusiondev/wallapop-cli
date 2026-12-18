# Coverage: Wallapop web features against the CLI

Every page and operation of the Wallapop web app (es.wallapop.com) and the command that does it. The inventory is the route list of the web bundles (`docs/inventory.tsv`, rebuilt with `tools/`, see the end of this file) plus the hand-written task commands (`wallapop --help`). Nothing on the site needs a browser.

Status words: **done** = the command exists. For a read, *proven* = it answered live on a real account (reads only, paced); for a write the command previews offline and runs with `--confirm`; **writes are not proven**: the only test account (Wallapop test account A) is stopped by an SMS code at login (hard wall), and a real account is never written to. **added now** = new on 15 Dec 2026 (unreleased), found by re-reading the current web bundle. **impossible** = no way without a browser or a person, reason given.

Counts: 368 site routes in 368 inventory rows (195 reads executable, 173 writes or context-bound reads that preview only); 20 further bundle routes are excluded as not site features (tracking, static assets, vendor helpers; listed at the end); 27 routes added now; 32 task commands plus `wallapop api` (every other route, one command per route).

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
| Sales and shipments as seller, tracking, cancel | `sales-ongoing`, `deliveries`, `delivery`, `accept-seller-delivery-request`, `update-seller-delivery-request`, `delivery-cancel`, `bff-sales-as-seller` | done |
| Purchases and shipments as buyer | `deliveries --buyer`, `bff-sales-as-buyer`, `purchases`, `delivery-received`, `charge-cancel` | done |
| Disputes and claims | `dispute`, `dispute-accept`, `dispute-escalate`, `open-delivery-dispute`, `create-claim`, `claim-status`, `upload-dispute-evidence` | done, writes unproven |
| Reviews: write and pending | `review-create`, `pending-reviews`, `reviews`, `reviews-patch` | done, writes unproven; `reviews-patch` added now; `pending-reviews` checks `reviews-sales` per sale, `review-create` resolves item and chat ids to the sale |
| Wallet: balance, history, payout, top-up | `wallet`, `balance-history`, `payout`, `create-wallet-top-up`, `payments-top-ups` | done |
| Cards, bank account, Bizum, invoices, billing data, fiscal (DAC7) data | `payment-cards`, `add-payment-card`, `bank-account`, `add-payout-bank-account`, `payments-bizum-phones`, `billing-info`, `fiscal-data`, `request-invoice-document` | done; adding a card or a bank account is a browser step (Stripe, 3-D Secure): impossible without one, preview only |
| Shipping addresses, carrier offices, delivery schedule | `delivery-addresses-main`, `add-delivery-address`, `update-delivery-address`, `add-carrier-office-address`, `update-delivery-schedule` | done |
| PRO subscription, perks, loyalty, impact | `subscriptions`, `subscriptions-perks`, `subscription-edit|cancel|continue`, `loyalty`, `promotions-loyalty-campaign`, `bff-personal-impact-stats` | done; subscribing needs a card |
| Profile: photo, cover, name, location, bio | `profile-set`, `profile-image`, `profile-cover`, `profile-location`, `store-location` | done, writes unproven |
| Account: email, password, 2-step login (MFA), consents, notifications, vacation mode, account type, delete | `email-set`, `email-change`, `password-change`, `mfa-approve-post`, `mfa-reject-post`, `mfa-put`, `validate-mfa-code`, `consents-set`, `notifications-me-config`, `enable-notification`, `disable-notification`, `set-vacation-mode`, `update-account-type`, `account-delete` | done, writes unproven; MFA calls added now |
| Log in / out | `log-in`, `log-out` | login impossible without a browser (AWS WAF + reCAPTCHA); the session comes from the owner Chrome profile files |
| Car listings: brands, models, versions, warranty | `suggesters-cars-*`, `attributes-cars-*`, `purchasable-car-warranty-request-status`, `purchasable-car-warranty-requests-post` | done; warranty calls need a vehicle listing (preview only) |
| Wallapop real-time features: push, typing, presence |  | impossible, no use for a CLI (PubNub presence) |

## Routes by area

Each row is one inventory row: the command that calls it, `read` (proven live, executable) or `preview` (write, or a read that needs context no account could give), and `new` for routes added on 15 Dec 2026.

### Search and browse (35)

| Method | Route | Command | Mode |
|---|---|---|---|
| GET | `api/v3/attributes/brand/options` | `attributes-brand-options` | read |
| GET | `api/v3/attributes/cars/bodytype/options` | `attributes-cars-bodytype-options` | read |
| GET | `api/v3/attributes/cars/engine/options` | `attributes-cars-engine-options` | read |
| GET | `api/v3/attributes/cars/gearbox/options` | `attributes-cars-gearbox-options` | read |
| GET | `api/v3/attributes/cars/{}/options` | `attributes-cars-options` | read |
| GET | `api/v3/categories` | `categories` | read |
| POST | `api/v3/categories/suggester` | `suggest-categories` | read |
| GET | `api/v3/discover-content` | `discover-content` | preview (new) |
| GET | `api/v3/discover-content/next-page` | `discover-content-next-page` | preview (new) |
| GET | `api/v3/fashion/keys/size` | `fashion-keys-size` | read |
| GET | `api/v3/navigation/categories` | `nav-categories` | read |
| POST | `api/v3/personalization/categories` | `personalization-categories-post` | preview (new) |
| POST | `api/v3/personalization/feedback` | `personalization-feedback-post` | preview (new) |
| GET | `api/v3/search/components` | `search-components` | read |
| GET | `api/v3/search/filters/regular-filters` | `search-filters` | read |
| POST | `api/v3/search/query-image` | `search-image` | preview |
| GET | `api/v3/search/section` | `search` | read |
| GET | `api/v3/searchalerts/savedsearch` | `saved-searches` | read |
| POST | `api/v3/searchalerts/savedsearch` | `saved-search-add` | preview |
| GET | `api/v3/searchalerts/savedsearch/alerts/total-hits` | `savedsearch-hits` | read |
| HEAD | `api/v3/searchalerts/savedsearch/exists` | `check-saved-search` | read |
| GET | `api/v3/searchalerts/savedsearch/search` | `searchalerts-savedsearch-search` | read |
| DELETE | `api/v3/searchalerts/savedsearch/{}` | `saved-search-delete` | preview |
| GET | `api/v3/searchalerts/savedsearch/{}` | `searchalerts-savedsearch` | read |
| POST | `api/v3/searchalerts/savedsearch/{}/alert/enable` | `enable-saved-search-alert` | preview |
| GET | `api/v3/searchalerts/savedsearch/{}/search` | `search-saved-alert` | read |
| GET | `api/v3/suggested-item-data/{}` | `suggested-item-data` | read |
| GET | `api/v3/suggesters/cars/brands` | `suggesters-cars-brands` | read |
| GET | `api/v3/suggesters/cars/brands-and-models` | `suggesters-cars-brands-and-models` | read |
| GET | `api/v3/suggesters/cars/info` | `suggesters-cars-info` | read |
| GET | `api/v3/suggesters/cars/models` | `suggesters-cars-models` | read |
| GET | `api/v3/suggesters/cars/versions` | `suggesters-cars-versions` | read |
| GET | `api/v3/suggesters/cars/years` | `suggesters-cars-years` | read |
| GET | `api/v3/suggesters/nonlocated` | `suggest` | read |
| GET | `sdui/{}` | `sdui` | read |

### Item page and recommendations (14)

| Method | Route | Command | Mode |
|---|---|---|---|
| GET | `api/v3/item-detail/components` | `item-detail-components` | read (new) |
| DELETE | `api/v3/items/{}` | `delete` | preview |
| GET | `api/v3/items/{}` | `item` | read |
| PUT | `api/v3/items/{}` | `edit` | preview |
| GET | `api/v3/items/{}/actions-allowed` | `item-actions` | read |
| GET | `api/v3/items/{}/active-purchases` | `item-purchases` | read |
| GET | `api/v3/items/{}/counters` | `counters` | read |
| GET | `api/v3/items/{}/vertical` | `item-vertical` | read |
| POST | `api/v3/recommendations/favorite-lists/{}` | `recommend-favorite-lists` | read |
| GET | `api/v3/recommendations/{}` | `recommendations` | read (new) |
| GET | `api/v3/statistics/item/{}` | `statistics-item` | read |
| GET | `api/v3/users/{}/latest-car` | `users-latest-car` | read |
| GET | `api/v3/web/items/{}/available-reactivation-products` | `reactivation-products` | read |
| GET | `bff/delivery/items/{}/detail/item-detail` | `delivery-item-detail` | read |

### Other people: profile, reviews, follow (22)

| Method | Route | Command | Mode |
|---|---|---|---|
| POST | `api/v3/reviews` | `review-create` | preview |
| GET | `api/v3/reviews/sales/{}` | `reviews-sales` | read |
| GET | `api/v3/reviews/{}` | `reviews-get` | read (new) |
| PATCH | `api/v3/reviews/{}` | `reviews-patch` | preview (new) |
| GET | `api/v3/reviews/{}/translation` | `reviews-translation` | read (new) |
| HEAD | `api/v3/reviews/{}/{}` | `check-review` | read |
| GET | `api/v3/user/items/review` | `user-items-review` | read |
| GET | `api/v3/user/type` | `account-type` | read |
| PUT | `api/v3/user/type` | `update-account-type` | preview |
| GET | `api/v3/users/me/users/favorites` | `followed-users` | read |
| GET | `api/v3/users/{}` | `user` | read |
| GET | `api/v3/users/{}/chat-type` | `users-chat-type` | read |
| GET | `api/v3/users/{}/extra-info` | `users-extra-info` | read |
| GET | `api/v3/users/{}/favorite` | `user-follow-state` | read |
| PUT | `api/v3/users/{}/favorite` | `follow` | preview |
| GET | `api/v3/users/{}/items` | `user-items` | read |
| GET | `api/v3/users/{}/reviews` | `users-reviews` | read (new) |
| GET | `api/v3/users/{}/reviews/summary` | `user-reviews` | read |
| GET | `api/v3/users/{}/seller-info` | `users-seller-info` | read (new) |
| GET | `api/v3/users/{}/stats` | `users-stats` | read (new) |
| GET | `api/v3/users/{}/type` | `users-type` | read |
| GET | `bff/sales/reviews/user-profile` | `reviews` | read |

### Favourites, favourite lists, saved searches (10)

| Method | Route | Command | Mode |
|---|---|---|---|
| GET | `api/v3/favorite-lists` | `favorite-lists` | read |
| POST | `api/v3/favorite-lists` | `favorite-list-create` | preview |
| DELETE | `api/v3/favorite-lists/{}` | `favorite-list-delete` | preview |
| GET | `api/v3/favorite-lists/{}` | `favorite-list-items` | read |
| PATCH | `api/v3/favorite-lists/{}` | `favorite-list-rename` | preview |
| GET | `api/v3/favorite-lists/{}/available-items` | `favorite-lists-available-items` | read |
| POST | `api/v3/favorite-lists/{}/items` | `favorite-list-add` | preview |
| DELETE | `api/v3/favorite-lists/{}/items/{}` | `favorite-list-remove` | preview |
| PUT | `api/v3/items/{}/favorite` | `favorite` | preview |
| GET | `api/v3/user/items/favorited` | `favorites` | read |

### Chat (20)

| Method | Route | Command | Mode |
|---|---|---|---|
| GET | `api/v3/ai-pg/chatbot` | `ai-pg-chatbot` | preview |
| POST | `api/v3/ai-pg/chatbot` | `start-support-chat` | preview |
| POST | `api/v3/ai-pg/chatbot/{}/message/query` | `ask-support-chatbot` | preview |
| POST | `api/v3/ai-pg/chatbot/{}/message/ticket` | `create-support-ticket` | preview |
| POST | `api/v3/ai-pg/chatbot/{}/message/{}/feedback` | `rate-support-answer` | preview |
| PUT | `api/v3/conversations/{}/buyer-phone-number` | `buyer-phone` | preview |
| GET | `api/v3/instant-messaging/archive/conversation/{}/messages` | `archived-messages` | read |
| POST | `api/v3/instant-messaging/conversation` | `create-conversation` | preview |
| PUT | `api/v3/instant-messaging/conversations/archive` | `archive` | preview |
| POST | `api/v3/instant-messaging/conversations/translate` | `translate` | read |
| PUT | `api/v3/instant-messaging/conversations/unarchive` | `unarchive` | preview |
| GET | `api/v3/instant-messaging/messages/unread` | `unread` | read |
| DELETE | `api/v3/instant-messaging/privacy/user` | `unblock` | preview |
| PUT | `api/v3/instant-messaging/privacy/user` | `block` | preview |
| GET | `api/v3/zendesk/auth` | `zendesk-auth` | preview |
| GET | `bff/messaging/archived` | `bff-messaging-archived` | read |
| GET | `bff/messaging/conversation/{}` | `chat` | read |
| GET | `bff/messaging/inbox` | `chats` | read |
| GET | `publish/{pub}/{sub}/0/{channel}/0/{message}` | `reply` | preview |
| POST | `v1/message-actions/{sub}/channel/{channel}/message/{timetoken}` | `read` | preview |

### My listings: publish, edit, state, photos, bumps (57)

| Method | Route | Command | Mode |
|---|---|---|---|
| POST | `api/v3/assessment/operation-attempt` | `record-assessment-attempt` | preview |
| POST | `api/v3/catalog-management/search` | `search-my-catalogue` | read |
| GET | `api/v3/catalog-management/slots-info` | `bumps` | read |
| DELETE | `api/v3/items` | `bulk-delete` | preview |
| POST | `api/v3/items` | `create-item` | preview |
| PUT | `api/v3/items/activate` | `activate-items` | preview |
| PUT | `api/v3/items/inactivate` | `deactivate-items` | preview |
| PUT | `api/v3/items/reserve` | `reserve-items` | preview |
| POST | `api/v3/items/upload/components` | `item-form-components` | read |
| PUT | `api/v3/items/{}/activate` | `activate` | preview |
| GET | `api/v3/items/{}/conversation-users` | `buyers` | read |
| PUT | `api/v3/items/{}/dismiss-price-suggestion` | `items-dismiss-price-suggestion-put` | preview (new) |
| GET | `api/v3/items/{}/edit` | `item-edit` | read |
| PUT | `api/v3/items/{}/inactivate` | `deactivate` | preview |
| DELETE | `api/v3/items/{}/picture/{}` | `photo-delete` | preview |
| POST | `api/v3/items/{}/picture2` | `photo-add` | preview |
| PUT | `api/v3/items/{}/reactivate` | `reactivate` | preview |
| POST | `api/v3/items/{}/report` | `report-item` | preview |
| PUT | `api/v3/items/{}/reserve` | `reserve` | preview |
| PUT | `api/v3/items/{}/sale_price` | `update-sale-price` | preview |
| PUT | `api/v3/items/{}/sold` | `sold` | preview |
| GET | `api/v3/pay-per-listing/landing` | `pay-per-listing-landing` | read |
| PUT | `api/v3/protool/autorenew/update` | `autorenew-cancel` | preview |
| GET | `api/v3/protool/calls` | `calls` | read |
| PUT | `api/v3/protool/calls/hide` | `hide-pro-calls` | preview |
| PUT | `api/v3/protool/calls/{}/hide` | `call-hide` | preview |
| PUT | `api/v3/protool/calls/{}/unhide` | `call-unhide` | preview |
| GET | `api/v3/protool/dashboard/statistics` | `protool-dashboard-statistics` | read |
| POST | `api/v3/protool/extraInfo` | `pro-info` | preview |
| POST | `api/v3/protool/purchaseItems` | `bump-pro-items` | preview |
| GET | `api/v3/purchasable/car-warranty/request-status` | `purchasable-car-warranty-request-status` | preview (new) |
| POST | `api/v3/purchasable/car-warranty/requests` | `purchasable-car-warranty-requests-post` | preview (new) |
| POST | `api/v3/purchasable/{}` | `check-purchasable` | preview |
| POST | `api/v3/purchasable/{}/charge` | `purchasable-charge-post` | preview (new) |
| GET | `api/v3/purchasable/{}/info` | `purchasable-info` | preview (new) |
| POST | `api/v3/sales` | `record-in-person-sale` | preview |
| GET | `api/v3/sales/ongoing` | `sales-ongoing` | read |
| GET | `api/v3/smartbump` | `smartbump` | read |
| PATCH | `api/v3/smartbump` | `update-smart-bump` | preview |
| POST | `api/v3/steps` | `upload-next-step` | preview |
| PUT | `api/v3/stock/{}` | `update-stock` | preview |
| GET | `api/v3/upload/me/config` | `upload-me-config` | read |
| PUT | `api/v3/upload/me/config/{}` | `update-upload-config` | preview |
| GET | `api/v3/upload/{}/isbn/{}` | `upload-isbn` | read |
| POST | `api/v3/upload/{}/pictures` | `upload-draft-photo` | preview |
| GET | `api/v3/user/items` | `listings` | read |
| GET | `api/v3/user/items/sold` | `listings --sold` | read |
| POST | `api/v3/visibility/bump/purchase` | `bump-buy` | preview |
| GET | `api/v3/visibility/bump/purchase/{}` | `visibility-bump-purchase` | read |
| POST | `api/v3/visibility/bumps` | `bump-use` | preview |
| POST | `api/v3/visibility/bumps/schedule` | `bump-schedule` | preview |
| PUT | `api/v3/visibility/bumps/schedule/{}/cancel` | `bump-schedule-cancel` | preview |
| GET | `api/v3/visibility/bumps/scheduled` | `bumps-scheduled` | read |
| GET | `api/v3/visibility/bumps/{}/balance` | `bumps-balance` | read |
| GET | `api/v3/visibility/view/bump/available` | `visibility-view-bump-available` | read |
| GET | `api/v3/visibility/view/bump/selection` | `visibility-view-bump-selection` | read |
| GET | `api/v3/web/items/mine/purchases` | `purchases` | read |

### Buying: offers, shipping requests, local payment (50)

| Method | Route | Command | Mode |
|---|---|---|---|
| GET | `api/v3/delivery/abandon_checkout_reasons/delivery` | `delivery-abandon-checkout-reasons-delivery` | read |
| GET | `api/v3/delivery/abandon_checkout_reasons/payment` | `delivery-abandon-checkout-reasons-payment` | read |
| POST | `api/v3/delivery/bundle/draft` | `create-bundle-draft` | preview |
| GET | `api/v3/delivery/bundle/users/{}/items` | `delivery-bundle-users-items` | read (new) |
| GET | `api/v3/delivery/buyer/calculator/costs` | `delivery-buyer-calculator-costs` | read |
| POST | `api/v3/delivery/buyer/calculator/costs` | `calculate-bundle-delivery-cost` | read |
| GET | `api/v3/delivery/buyer/calculator/local-costs` | `delivery-buyer-calculator-local-costs` | read |
| POST | `api/v3/delivery/buyer/offers` | `make-buyer-offer` | preview |
| POST | `api/v3/delivery/buyer/purchasable-addons` | `list-purchasable-delivery-addons` | read |
| GET | `api/v3/delivery/buyer/requests` | `buyer-requests` | read |
| POST | `api/v3/delivery/buyer/requests` | `create-buyer-delivery-request` | preview |
| GET | `api/v3/delivery/buyer/requests/details` | `delivery-buyer-requests-details` | read |
| GET | `api/v3/delivery/buyer/requests/items/{}/details` | `delivery-buyer-requests-items-details` | read |
| GET | `api/v3/delivery/buyer/requests/{}` | `delivery-buyer-requests` | read |
| PUT | `api/v3/delivery/buyer/requests/{}/charge/cancel` | `cancel-delivery-request-charge` | preview |
| GET | `api/v3/delivery/buyer/requests/{}/checkout_status` | `delivery-buyer-requests-checkout-status` | read |
| GET | `api/v3/delivery/carrier-drop-off-mode/request/{}` | `delivery-carrier-drop-off-mode-request` | read |
| GET | `api/v3/delivery/chat/details` | `delivery-chat-details` | read |
| GET | `api/v3/delivery/countries` | `delivery-countries` | read |
| POST | `api/v3/delivery/local-transaction/{}/cancel` | `delivery-local-cancel` | preview |
| GET | `api/v3/delivery/local/is_allowed` | `delivery-local-is-allowed` | read |
| PATCH | `api/v3/delivery/offers/{}/offer-price` | `update-delivery-offer-price` | preview |
| PATCH | `api/v3/delivery/offers/{}/status` | `update-delivery-offer-status` | preview |
| GET | `api/v3/delivery/postal_codes` | `delivery-postal-codes` | read |
| GET | `api/v3/delivery/request/payment/start/{}` | `delivery-request-payment-start` | preview |
| GET | `api/v3/delivery/weight/tiers/with-suggestion` | `weight-tiers` | read |
| GET | `api/v3/payments/charge_user/start_user_interaction/{}` | `payments-charge-user-start-user-interaction` | preview |
| GET | `api/v3/payments/charges/interaction-routing/retryable` | `payments-charges-interaction-routing-retryable` | read |
| PUT | `api/v3/payments/charges/{}/cancel/by_buyer` | `charge-cancel` | preview |
| GET | `api/v3/payments/charges/{}/interaction-routing` | `interaction-routing` | read |
| GET | `api/v3/payments/charges/{}/refund` | `payments-charges-refund` | read |
| POST | `api/v3/payments/charges/{}/refund` | `request-charge-refund` | preview |
| GET | `api/v3/payments/charges/{}/status` | `payments-charges-status` | preview (new) |
| POST | `api/v3/payments/local` | `create-local-payment` | preview |
| GET | `api/v3/payments/local/fees/calculator` | `payments-local-fees-calculator` | read |
| POST | `api/v3/payments/local/notify` | `notify-local-payment` | preview |
| POST | `api/v3/payments/local/{}/confirm` | `confirm-local-payment` | preview |
| POST | `api/v3/payments/local/{}/reject` | `reject-local-payment` | preview |
| GET | `bff/delivery/buyer/delivery-methods` | `bff-delivery-buyer-delivery-methods` | read |
| GET | `bff/delivery/carrier-offices/dropoff` | `bff-delivery-carrier-offices-dropoff` | read |
| GET | `bff/delivery/carrier-offices/pickup` | `bff-delivery-carrier-offices-pickup` | read |
| GET | `bff/delivery/costs` | `bff-delivery-costs` | read |
| GET | `bff/delivery/make-an-offer` | `bff-delivery-make-an-offer` | read |
| GET | `bff/delivery/offer-details` | `bff-delivery-offer-details` | read |
| GET | `bff/delivery/offer-routing` | `bff-delivery-offer-routing` | read (new) |
| GET | `bff/delivery/rules` | `delivery-rules` | read |
| GET | `bff/delivery/type` | `delivery-type` | read |
| GET | `bff/delivery/user_schedule` | `bff-delivery-user-schedule` | read |
| GET | `bff/payments/local/qr/{}` | `bff-payments-local-qr` | read |
| GET | `bff/payments/local/{}` | `bff-payments-local` | read |

### Selling and shipments: requests, tracking, disputes, claims (35)

| Method | Route | Command | Mode |
|---|---|---|---|
| GET | `api/v3/claim-forms/{}` | `claim-forms` | read |
| POST | `api/v3/claims` | `create-claim` | preview |
| GET | `api/v3/delivery/cancellation_reasons/request` | `delivery-cancellation-reasons-request` | read |
| GET | `api/v3/delivery/cancellation_reasons/transaction` | `delivery-cancellation-reasons-transaction` | read |
| GET | `api/v3/delivery/dispute/issues/{}` | `delivery-dispute-issues` | read |
| GET | `api/v3/delivery/dispute/options/buyer` | `delivery-dispute-options-buyer` | read |
| PATCH | `api/v3/delivery/dispute/{}/quality-check/seller/approve` | `delivery-quality-approve` | preview |
| PATCH | `api/v3/delivery/dispute/{}/quality-check/seller/report-issue` | `delivery-quality-report` | preview |
| POST | `api/v3/delivery/disputes/evidences` | `upload-dispute-evidence` | preview |
| PATCH | `api/v3/delivery/disputes/{}` | `update-delivery-dispute` | preview |
| GET | `api/v3/delivery/seller/requests` | `seller-requests` | read |
| GET | `api/v3/delivery/seller/requests/{}` | `delivery-seller-requests` | read |
| PATCH | `api/v3/delivery/seller/requests/{}` | `update-seller-delivery-request` | preview |
| POST | `api/v3/delivery/seller/requests/{}/accept` | `accept-seller-delivery-request` | preview |
| GET | `api/v3/delivery/transaction/experience-rating` | `delivery-transaction-experience-rating` | read |
| POST | `api/v3/delivery/transaction/experience-rating` | `rate-delivery-experience` | preview |
| DELETE | `api/v3/delivery/transaction/{}/cancel/by_seller` | `delivery-cancel` | preview |
| POST | `api/v3/delivery/transaction/{}/shipping/delivery/manual_by_buyer` | `delivery-received` | preview |
| GET | `api/v3/delivery/transactions` | `delivery-for` | read |
| PATCH | `api/v3/delivery/transactions/{}/claim_period/by_buyer` | `expire-claim-period` | preview |
| GET | `api/v3/delivery/transactions/{}/claim_period/status` | `claim-status` | read |
| POST | `api/v3/delivery/transactions/{}/disputes` | `open-delivery-dispute` | preview |
| PATCH | `api/v3/delivery/user_preferences/kyc/status/ack` | `kyc-ack` | preview |
| GET | `bff/delivery/deliveries/ongoing/as_buyer` | `bff-delivery-deliveries-ongoing-as-buyer` | read |
| GET | `bff/delivery/deliveries/ongoing/as_seller` | `deliveries` | read |
| GET | `bff/delivery/self_service/dispute/form` | `bff-delivery-self-service-dispute-form` | read |
| GET | `bff/delivery/self_service/dispute/header` | `bff-delivery-self-service-dispute-header` | read |
| GET | `bff/delivery/self_service/disputes/{}/summary` | `bff-delivery-self-service-disputes-summary` | read |
| GET | `bff/delivery/self_service/disputes/{}/translation` | `bff-delivery-self-service-disputes-translation` | read |
| GET | `bff/delivery/transaction-tracking` | `bff-delivery-transaction-tracking` | read |
| GET | `bff/delivery/transaction-tracking-details` | `delivery` | read |
| GET | `bff/delivery/transaction-tracking/instructions` | `bff-delivery-transaction-tracking-instructions` | read |
| GET | `bff/sales/as_buyer` | `bff-sales-as-buyer` | read |
| GET | `bff/sales/as_seller` | `bff-sales-as-seller` | read |
| GET | `bff/sales/{}/create-review` | `bff-sales-create-review` | read |

### Wallet and payments (67)

| Method | Route | Command | Mode |
|---|---|---|---|
| GET | `api/v3/delivery/addresses/main` | `delivery-addresses-main` | read |
| POST | `api/v3/delivery/addresses/main` | `add-delivery-address` | preview |
| PUT | `api/v3/delivery/addresses/main` | `update-delivery-address` | preview |
| DELETE | `api/v3/delivery/addresses/main/{}` | `delete-delivery-address` | preview |
| POST | `api/v3/delivery/me/carrier-office-addresses` | `add-carrier-office-address` | preview |
| PUT | `api/v3/delivery/me/carrier-office-addresses/{}` | `update-carrier-office-address` | preview |
| GET | `api/v3/fiscal/data` | `fiscal-data` | read |
| PUT | `api/v3/fiscal/data` | `update-fiscal-data` | preview |
| GET | `api/v3/fiscal/data/report` | `fiscal-data-report` | read |
| GET | `api/v3/fiscal/data/report/{}` | `fiscal-report-download` | read |
| PUT | `api/v3/fiscal/data/with-dsa` | `submit-fiscal-data-with-dsa` | preview |
| DELETE | `api/v3/payments/bank_accounts/main` | `delete-payout-bank-account` | preview |
| GET | `api/v3/payments/bank_accounts/main` | `bank-account` | read |
| POST | `api/v3/payments/bank_accounts/main` | `add-payout-bank-account` | preview |
| PUT | `api/v3/payments/bank_accounts/main` | `update-payout-bank-account` | preview |
| GET | `api/v3/payments/bank_accounts/main/short` | `payments-bank-accounts-main-short` | read |
| PUT | `api/v3/payments/billing-info` | `billing-info-set` | preview |
| GET | `api/v3/payments/billing-info/invoice/document/{}` | `payments-billing-info-invoice-document` | read |
| POST | `api/v3/payments/billing-info/invoice/document/{}` | `request-invoice-document` | preview |
| GET | `api/v3/payments/billing-info/me` | `billing-info` | read |
| DELETE | `api/v3/payments/billing-info/{}` | `billing-info-delete` | preview |
| DELETE | `api/v3/payments/bizum-phones` | `bizum-phone-delete` | preview |
| GET | `api/v3/payments/bizum-phones` | `payments-bizum-phones` | read |
| POST | `api/v3/payments/bizum-phones` | `bizum-phone-add` | preview |
| PUT | `api/v3/payments/bizum-phones` | `bizum-phone-change` | preview |
| POST | `api/v3/payments/c2b/pack-order/create` | `pack-order` | preview |
| POST | `api/v3/payments/c2b/stripe/incomplete-subscription/{}` | `create-incomplete-subscription` | preview |
| POST | `api/v3/payments/c2b/stripe/payment_intents/{}` | `payment-intent` | preview |
| POST | `api/v3/payments/c2b/stripe/payment_intents/{}/confirm` | `payment-intent-confirm` | preview |
| GET | `api/v3/payments/c2b/stripe/payment_methods/cards` | `stripe-cards` | read |
| PUT | `api/v3/payments/c2b/stripe/payment_methods/{}/attach` | `stripe-attach` | preview |
| PUT | `api/v3/payments/c2b/stripe/payment_methods/{}/default` | `stripe-default` | preview |
| POST | `api/v3/payments/c2b/stripe/payment_methods/{}/detach` | `stripe-detach` | preview |
| GET | `api/v3/payments/c2b/stripe/setup_intent_secret` | `stripe-setup-intent` | preview |
| PUT | `api/v3/payments/c2b/stripe/subscription/cancel/{}` | `subscription-cancel` | preview |
| GET | `api/v3/payments/c2b/stripe/subscription/payment_attempt/{}` | `payments-c2b-stripe-subscription-payment-attempt` | read |
| PUT | `api/v3/payments/c2b/stripe/subscription/payment_attempt/{}` | `subscription-retry` | preview |
| PUT | `api/v3/payments/c2b/stripe/subscription/unsubscription/cancel/{}` | `subscription-continue` | preview |
| PUT | `api/v3/payments/c2b/stripe/subscription/{}` | `subscription-edit` | preview |
| POST | `api/v3/payments/c2b/stripe/subscription/{}/bumpPackage` | `add-subscription-bump-package` | preview |
| PUT | `api/v3/payments/c2b/stripe/subscription/{}/bumpPackage` | `update-subscription-bump-package` | preview |
| DELETE | `api/v3/payments/c2b/stripe/subscription/{}/bumpPackage/{}` | `remove-subscription-bump-package` | preview |
| GET | `api/v3/payments/c2b/stripe/subscription/{}/preview` | `payments-c2b-stripe-subscription-preview` | read |
| POST | `api/v3/payments/c2b/stripe/subscription/{}/schedules/{}/cancel` | `cancel-subscription-schedule` | preview |
| PUT | `api/v3/payments/c2b/stripe/subscription/{}/tier` | `change-subscription-tier` | preview |
| GET | `api/v3/payments/c2b/stripe/subscriptions/transactions` | `payments-c2b-stripe-subscriptions-transactions` | read |
| DELETE | `api/v3/payments/cards` | `remove-payment-card` | preview |
| GET | `api/v3/payments/cards` | `payment-cards` | read |
| POST | `api/v3/payments/cards` | `add-payment-card` | preview |
| PUT | `api/v3/payments/cards` | `update-payment-card` | preview |
| GET | `api/v3/payments/cards/start_3ds/{}` | `payments-cards-start-3ds` | preview |
| POST | `api/v3/payments/kyc/documents` | `upload-kyc-documents` | preview |
| GET | `api/v3/payments/packs` | `packs` | read |
| POST | `api/v3/payments/pay_user_bank_account_from_user_wallet` | `payout` | preview |
| HEAD | `api/v3/payments/pay_user_bank_accounts` | `check-payout-bank-account` | read |
| GET | `api/v3/payments/payment-methods` | `payments-payment-methods` | read |
| GET | `api/v3/payments/perks/me` | `perks` | read |
| GET | `api/v3/payments/products` | `products` | read |
| POST | `api/v3/payments/top-ups` | `create-wallet-top-up` | preview |
| GET | `api/v3/payments/top-ups/fees/calculator` | `payments-top-ups-fees-calculator` | read |
| GET | `api/v3/payments/top-ups/{}` | `payments-top-ups` | read |
| GET | `api/v3/payments/user/flows/status` | `payments-status` | read |
| POST | `api/v3/payments/user_payment_preferences` | `set-payment-preferences` | preview |
| PUT | `api/v3/payments/user_payment_preferences/{}` | `update-payment-preference` | preview |
| GET | `api/v3/payments/wallets/main` | `wallet` | read |
| GET | `bff/delivery/wallets/balance_history` | `balance-history` | read |
| GET | `bff/payments/user_payment_preferences` | `bff-payments-user-payment-preferences` | read |

### Subscriptions and PRO tools (19)

| Method | Route | Command | Mode |
|---|---|---|---|
| GET | `api/v3/ads/configuration/user/{}` | `ads-configuration-user` | read (new) |
| GET | `api/v3/promotions/loyalty` | `promotions-loyalty` | read |
| GET | `api/v3/promotions/loyalty/campaign` | `promotions-loyalty-campaign` | read (new) |
| GET | `api/v3/promotions/loyalty/history` | `promotions-loyalty-history` | read |
| GET | `api/v3/promotions/loyalty/profile` | `loyalty` | read |
| GET | `api/v3/promotions/loyalty/statistics` | `promotions-loyalty-statistics` | read |
| GET | `api/v3/pros-statistics` | `pros-statistics` | read |
| GET | `api/v3/statistics/user` | `statistics-user` | read |
| GET | `api/v3/subscriptions` | `subscriptions` | read |
| GET | `api/v3/subscriptions/perks` | `subscriptions-perks` | read |
| GET | `api/v3/subscriptions/perks/featured_profile` | `subscriptions-perks-featured-profile` | read |
| PUT | `api/v3/subscriptions/perks/featured_profile` | `update-featured-profile` | preview |
| GET | `api/v3/subscriptions/products/bumps/packages` | `subscriptions-products-bumps-packages` | read |
| GET | `api/v3/subscriptions/products/bumps/packages/preview` | `subscriptions-products-bumps-packages-preview` | read |
| GET | `api/v3/subscriptions/products/{}/benefits` | `subscriptions-products-benefits` | read |
| GET | `api/v3/subscriptions/products/{}/coupons/{}` | `subscriptions-products-coupons` | read |
| GET | `api/v3/subscriptions/{}/action-allowed/update` | `subscriptions-action-allowed-update` | read |
| GET | `api/v3/subscriptions/{}/type` | `subscriptions-type` | read (new) |
| GET | `bff/personal-impact-stats` | `bff-personal-impact-stats` | read |

### Account and settings (38)

| Method | Route | Command | Mode |
|---|---|---|---|
| GET | `api/auth/go-to-signout` | `auth-go-to-signout` | preview |
| POST | `api/v3/access/authorize` | `log-in` | preview |
| POST | `api/v3/access/facebook` | `log-in-with-facebook` | preview |
| GET | `api/v3/countries/frequent` | `countries-frequent` | read |
| POST | `api/v3/mfa/approve` | `mfa-approve-post` | preview (new) |
| POST | `api/v3/mfa/reject` | `mfa-reject-post` | preview (new) |
| POST | `api/v3/mfa/resend-authorization` | `resend-mfa-code` | preview |
| POST | `api/v3/mfa/validate` | `validate-mfa-code` | preview |
| PUT | `api/v3/mfa/{}` | `mfa-put` | preview (new) |
| GET | `api/v3/notifications/me/config` | `notifications-me-config` | read |
| POST | `api/v3/notifications/me/{}/disable` | `disable-notification` | preview |
| POST | `api/v3/notifications/me/{}/enable` | `enable-notification` | preview |
| POST | `api/v3/user-consents` | `consents-set` | preview |
| GET | `api/v3/user/billing-info` | `user-billing-info` | read |
| PUT | `api/v3/user/billing-info` | `update-user-billing-info` | preview |
| PUT | `api/v3/user/preferences/vacation_mode` | `set-vacation-mode` | preview |
| GET | `api/v3/users/me` | `me` | read |
| POST | `api/v3/users/me` | `profile-set` | preview |
| POST | `api/v3/users/me/bumped-profile/store-location` | `store-location` | preview |
| GET | `api/v3/users/me/cover-image` | `users-me-cover-image` | read |
| POST | `api/v3/users/me/cover-image` | `profile-cover` | preview |
| POST | `api/v3/users/me/email` | `email-set` | preview |
| POST | `api/v3/users/me/email/change` | `email-change` | preview |
| GET | `api/v3/users/me/extra-info` | `me-extra-info` | read |
| POST | `api/v3/users/me/image` | `profile-image` | preview |
| PUT | `api/v3/users/me/location` | `profile-location` | preview |
| POST | `api/v3/users/me/password` | `password-change` | preview |
| POST | `api/v3/users/me/report/user/{}` | `report-user` | preview |
| GET | `api/v3/users/me/stats` | `me-stats` | read |
| PUT | `api/v3/users/me/terms-comms` | `update-communication-consent` | preview |
| POST | `api/v3/users/me/unsubscribe` | `account-delete` | preview |
| GET | `api/v3/users/me/unsubscribe/reason` | `unsubscribe-reasons` | read |
| POST | `api/v3/verification/mobile` | `request-mobile-verification` | preview |
| GET | `bff/user/preferences/vacation_mode/view` | `bff-user-preferences-vacation-mode-view` | read |
| POST | `shnm-portlet/api/v1/access.json/logout2` | `log-out` | preview |
| POST | `shnm-portlet/api/v1/access.json/passwordRecovery` | `request-password-recovery` | preview |
| POST | `shnm-portlet/api/v1/access.json/passwordRecovery/update` | `shnm-portlet-api-access-passwordrecovery-update-post` | preview (new) |
| POST | `shnm-portlet/api/v1/access.json/sendVerifyEmail` | `send-verification-email` | preview |

### Other (1)

| Method | Route | Command | Mode |
|---|---|---|---|
| PUT | `api/v3/delivery/user_schedule` | `update-delivery-schedule` | preview |

## Excluded from the site features

- `GET api/identity/v2/envelope`: third-party tracking (LiveRamp)
- `GET api/identity/v2/envelope/refresh`: third-party tracking (LiveRamp)
- `GET api/v3/featureflag`: separate host feature-flag.wallapop.com: public remote-config flags, no account data
- `GET api/v3/items/mine/{}`: unsubstantiated template
- `GET api/v3/premium/pay-per-listing/landing`: retired route; 404 on 20/11, replaced by api/v3/pay-per-listing/landing
- `DELETE design-system/{}.svg`: static SVG icons
- `GET design-system/{}.svg`: static SVG icons
- `POST log`: third-party fingerprint telemetry
- `GET version.json`: static asset
- `GET {A.webseoBaseUrl}api/auth/federated-session`: dynamic/vendor URL (no fixed route)
- `DELETE {m}/{?computed}.svg`: dynamic/vendor URL (no fixed route)
- `GET {m}/{?computed}.svg`: dynamic/vendor URL (no fixed route)
- `DELETE {t}/{?computed}.svg`: dynamic/vendor URL (no fixed route)
- `GET {t}/{?computed}.svg`: dynamic/vendor URL (no fixed route)
- `DELETE {}`: generic HTTP helper or mock handler (e.g. `t.get(baseUrl+o)`, MSW handlers in chunk-HYFV4TLX.js) that takes the path as a parameter: the con
- `GET {}`: generic HTTP helper or mock handler (e.g. `t.get(baseUrl+o)`, MSW handlers in chunk-HYFV4TLX.js) that takes the path as a parameter: the con
- `POST {}`: generic HTTP helper or mock handler (e.g. `t.get(baseUrl+o)`, MSW handlers in chunk-HYFV4TLX.js) that takes the path as a parameter: the con
- `PUT {}`: generic HTTP helper or mock handler (e.g. `t.get(baseUrl+o)`, MSW handlers in chunk-HYFV4TLX.js) that takes the path as a parameter: the con
- `POST {}/v1/identities/resolve`: analytics (tracking id)
- `GET {….key}/{t.key}`: dynamic/vendor URL (no fixed route)

## Rebuild

```sh
python3 -I tools/fetch-bundles.py wp BUNDLE_DIR
NODE_PATH=... node tools/resolve-routes.mjs wp BUNDLE_DIR > docs/routes.jsonl   # needs acorn
uv run --locked python tools/probe-contracts.py ./wallapop > docs/contracts.tsv
uv run --locked python tools/inventory.py --site wp --routes docs/routes.jsonl --cli ./wallapop --contracts docs/contracts.tsv --captured docs/endpoints.txt --live docs/live-evidence.tsv --actions docs/actions.tsv > inventory.new
```

Checked against the bundle of 15 Dec 2026 (web version 8.3407.x): the routes the older inventory knew and the new bundle no longer calls stay listed (they still answered when last run); the 27 routes below that bundle added were appended by hand from `inventory.py` output.
