# Wallapop endpoint coverage

The feature table (site page, command, status) is [docs/COVERAGE.md](docs/COVERAGE.md); this file is how the route inventory is rebuilt.

[Inventory](docs/inventory.tsv) links routes to commands, evidence and examples. The [action table](docs/actions.tsv) declares whether generated commands are reads or previews. [Response schemas](docs/response-schemas.json) describe the recorded reads.

`wallapop --json drift` checks the parser and the inventory offline. Add `--live` to compare the public web version, bundle and categories shape. `wallapop selftest` replays the packaged examples. The categories sample retains the observed schema without the full catalogue. Fetch the current catalogue with `wallapop --json categories`.

Regenerate the inventory from the public web bundle and the recorded route evidence:

```sh
python3 -I tools/fetch-bundles.py wp /tmp/wallapop-bundles
node tools/resolve-routes.mjs wp /tmp/wallapop-bundles > docs/routes.jsonl
uv run --locked python tools/probe-contracts.py ./wallapop > docs/contracts.tsv
uv run --locked python tools/inventory.py --site wp --routes docs/routes.jsonl --cli ./wallapop \
  --contracts docs/contracts.tsv --captured docs/endpoints.txt \
  --live docs/live-evidence.tsv --actions docs/actions.tsv > /tmp/wallapop-inventory.tsv
```

Review the generated inventory before replacing `docs/inventory.tsv`. Keep account captures outside version control.
