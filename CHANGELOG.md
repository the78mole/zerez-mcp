# Changelog

Every commit on `main` produces a release. The release notes are generated from the commit
messages and published on the
[GitHub Releases page](https://github.com/the78mole/zerez-mcp/releases).

The project follows [Semantic Versioning](https://semver.org/). Versions are derived from
[Conventional Commits](https://www.conventionalcommits.org/): `feat:` bumps the minor version, a
breaking change (`feat!:`, `fix(cli)!:`, ...) bumps the major version, and every other commit bumps
the patch version.

## 0.1.0

- Python client (`zerez.ZerezClient`) and CLI (`zerez`) for the public ZEREZ GraphQL backend:
  unit search with several keywords (AND), unit details with technical data, certificates with revision chain, norms,
  document download, raw GraphQL and schema introspection.
- MCP server over stdio (`zerez mcp`, `zerez-mcp`, extra `zerez-client[mcp]`) with read-only
  tools for unit search, unit details, certificates, certificate chain, document links and norms.
