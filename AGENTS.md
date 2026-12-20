# wallapop-cli
Unofficial CLI for Wallapop search, account reads and listing/chat actions; writes are previews until `--confirm`.
Skill: `skill/SKILL.md`

## Commands
| Task | Command |
|------|---------|
| Install | `uv sync --locked --group dev` |
| Test | `uv run --group dev pytest -q` |
| Test one | `uv run --group dev pytest tests/test_cli.py -k NAME` |
| Command inventory | `uv run --locked python scripts/command-inventory.py --check`; after changing the command surface, `--readme` rewrites the README help |

## Runtime
- Python 3.11+, uv. Account commands need the Wallapop session cookie in the cookie jar (`WALLAPOP_COOKIE_FILE`, renewed by every login) or in the user's Chrome profile, whose files the CLI re-reads by itself (once) when the session is missing or refused; the User-Agent is that Chrome's own. No password login exists: the login page needs a browser.

## Gotchas
- `wallapop` is one executable file at the repo root.
- Config is optional `KEY=VALUE` lines in `$XDG_CONFIG_HOME/wallapop-cli/config` (template: `config.example`); the environment wins. Keys: `WALLAPOP_CHROME_PROFILE`, `WALLAPOP_COOKIE_FILE`, `WALLAPOP_STATE_DIR`, `WALLAPOP_MIN_REQUEST_GAP`, `WALLAPOP_BROWSER_CMD`.
- `WALLAPOP_STATE_DIR` holds the shared request clock and the 429/403 cool-down: one command at a time, never loop a live command.
- `--live` commands (`doctor --live`, `drift --live`, `selftest --live`) hit the real site: run by hand or a scheduled health probe only. Tests are offline (sockets disabled, fictional fixtures).
- Documented JSON fields in `docs/` and the README stay stable; `COVERAGE.md` says how `tools/` rebuilds the route inventory.
