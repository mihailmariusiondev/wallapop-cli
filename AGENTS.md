# Wallapop CLI

This CLI searches Wallapop, reads account data, and previews listing and messaging actions.

- `wallapop` is the executable. `docs/` contains the routes, response schemas and scrubbed examples. `skill/` documents workflows.
- Run `uv run --locked --group dev pytest` offline and `uv run --locked python scripts/command-inventory.py --check`.
- Regenerate the README help with `scripts/command-inventory.py --readme` after changing the command surface. Keep documented JSON fields stable.
- Never commit personal data. Place non-secret settings in `$XDG_CONFIG_HOME/wallapop-cli/config` or environment variables. Use fictional examples for account data.
