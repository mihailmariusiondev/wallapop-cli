# Edit a listing

The write is a full update. Start with `wallapop --json item ITEM_ID` and `wallapop --json item-edit ITEM_ID`. Use `item-form-components --data JSON` with the item's ID and last taxonomy ID in `fields`, plus `{"action":"edit","id":"<new UUID>"}` in `mode`. The repo's `docs/fixtures/item-form-components.json` and `docs/fixtures/edit.json` show the exact field names of both requests.

Build the full update body from those responses:

- Under `attributes`, keep each filled form value. Use the string for text fields, the option `id` for dropdowns and combo boxes, and a number for `price_amount`. Apply the approved change.
- Copy the leaf category into `category_leaf_id`, set `apply_discount` to false, and keep the listing's latitude and longitude in `location` with `approximated` false.
- Carry over `shipping.user_allows_shipping` as `delivery.allowed_by_user`, `shipping.cost_configuration_id` as `delivery.cost_configuration_id`, and `type_attributes.up_to_kg.value` as `delivery.max_weight_kg` when present, as a number (the edit view answers the string `"20.0"`; Wallapop rejects a string with an empty HTTP 400, so send `20`).
- Keep the listing's image IDs and current order in `pictures` as `[{"id":"…","order":0},…]`. To add a separate photo, use `photo-add ITEM_ID FILE --order INDEX`; `--order 0` does not make it the main photo. To reorder, send this full update with the IDs in the new order (`listing edit` keeps the current one).

For a price, title or description change `wallapop --json listing edit ITEM_ID --price N` previews the requested fields offline and builds this body when executing with `--confirm`. Otherwise preview the complete request with `wallapop --json edit ITEM_ID --data JSON` (no `--confirm`). After an authorized update with `--confirm`, read the listing with `item` to verify the change.
