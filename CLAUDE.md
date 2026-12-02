# CLAUDE.md – zerez-mcp

**zerez-mcp** (GitHub `the78mole/zerez-mcp`, public, PyPI `zerez-client`) is a typed Python
client and CLI for ZEREZ, the German register of unit and component certificates
(<https://www.zerez.net>). It talks directly to the public HotChocolate GraphQL gateway behind
zerez.net. `zerez.mcp_server` exposes the client as an MCP server (stdio now, HTTP planned),
built on the official `mcp` SDK 2.x (`MCPServer`, not FastMCP), as the optional extra `mcp`.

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
- **Releases:** Every commit on `main` is a release: `pypi.yml` calculates the version from the
  subject (`feat:` minor, `!` major, else patch) with paulhatch/semantic-version, runs CI,
  publishes to PyPI with Trusted Publishing (environment `pypi`) and creates the GitHub Release.
  Treat a merge to `main` as a publication. The publish job must stay in `pypi.yml` (OIDC does not
  work from a reusable workflow). Renovate must never automerge.
- **Structure:** `client.py` (library, no CLI code), `queries.py` (GraphQL documents), `cli.py`
  (argparse CLI), `mcp_server.py` (MCP tools, read-only; never import `mcp` outside it). Tools map
  1:1 to library methods; raw GraphQL is not exposed as a tool.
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
