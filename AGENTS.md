# wallapop-cli
Unofficial CLI for Wallapop search, account reads and listing/chat actions; writes are previews until `--confirm`.
Skill: `skill/SKILL.md`

## Commands
| Task | Command |
|------|---------|
| Install | `uv sync --locked --group dev` |
| Test | `uv run --locked pytest` |
| Test one | `uv run --locked pytest tests/test_cli.py -k NAME` |
| Command inventory | `uv run --locked python scripts/command-inventory.py --check`; after changing the command surface, `--readme` rewrites the README help |

## Runtime
- Python 3.11+, uv; live requests are refused outside a mise install. Account commands use the session cookie in `WALLAPOP_COOKIE_FILE` (renewed by every login) or the user's Chrome profile files, re-read once when the session is missing or refused. No password login: that page needs a browser.

## Gotchas
- Optional config: `KEY=VALUE` lines in `$XDG_CONFIG_HOME/wallapop-cli/config` (template: `config.example`); the environment wins. Keys: `WALLAPOP_CHROME_PROFILE`, `WALLAPOP_COOKIE_FILE`, `WALLAPOP_STATE_DIR`, `WALLAPOP_MIN_REQUEST_GAP`, `WALLAPOP_BROWSER_CMD`, `WALLAPOP_USER_AGENT` (default: that Chrome's own), `WALLAPOP_PUBNUB_PUB`/`_SUB` (`reply`, `read`).
- `WALLAPOP_STATE_DIR` holds the shared request clock and the 429/403 cool-down: one command at a time, never loop a live command.
- `--live` commands (`doctor`, `drift`, `selftest`) hit the real site: by hand or a scheduled health probe only. Tests are offline (fictional fixtures).
- Documented JSON fields in `docs/` and the README stay stable; `COVERAGE.md` says how `tools/` finds the routes the inventory lacks.
