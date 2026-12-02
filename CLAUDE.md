# CLAUDE.md – zerez-mcp

**zerez-mcp** (GitHub `the78mole/zerez-mcp`, public, PyPI `zerez-client`) is a typed Python
client and CLI for ZEREZ, the German register of unit and component certificates
(<https://www.zerez.net>). It talks directly to the public HotChocolate GraphQL gateway behind
zerez.net. The next step is an MCP server on top of `zerez.client.ZerezClient`.

## Working rules

- **Language:** Talk to the user (Daniel, GitHub `the78mole`) in German. Everything in the
  repository is in **English** (README, docs, docstrings, comments, identifiers, commit messages),
  **except the CLI output and help texts**, which stay German like the labels on zerez.net.
- **Tools:** Python with `uv` (never pip/venv), build backend `hatchling`, Ruff (line length 100,
  rules `E,F,W,I,UP,B,SIM,RUF,DTZ`), mypy `strict`, pytest with respx, pre-commit with local hooks
  via `uv run --no-sync`. Ignore deliberate patterns with a comment giving the reason.
- **Python:** `>=3.10`, tested on 3.10–3.15.
- **CI:** Actions are pinned by SHA (OpenSSF Scorecard), runners by version (`ubuntu-26.04`);
  Renovate keeps both current. Look up current versions before adding an action, never copy them
  from memory.
- **Commits:** Conventional Commits with `Signed-off-by` (`git commit -s`).
- **Releases:** Only by hand. A published GitHub Release `vX.Y.Z` triggers `pypi.yml` (Trusted
  Publisher registered for `pypi.yml`, environment `pypi`). Never create a release unless the user
  asks for it.
- **Structure:** `client.py` (library, no CLI code), `queries.py` (GraphQL documents), `cli.py`
  (argparse CLI). Library methods map 1:1 to future MCP tools.
- **Backend quirks:** see the README section "The ZEREZ backend". Tests marked `live` hit the real
  backend; everything else uses respx mocks.

## Quick start

```bash
uv sync
uv run pytest
uv run pytest -m live
uv run pre-commit run --all-files
uv run zerez unit ZE-KAXY-Z16S-0001
```
