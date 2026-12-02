# Changelog

Release notes are generated from the commit messages and published on the
[GitHub Releases page](https://github.com/the78mole/zerez-mcp/releases).

The project follows [Semantic Versioning](https://semver.org/) and uses
[Conventional Commits](https://www.conventionalcommits.org/).

## Unreleased

- Python client (`zerez.ZerezClient`) and CLI (`zerez`) for the public ZEREZ GraphQL backend:
  unit search with several keywords (AND), unit details with technical data, certificates with revision chain, norms,
  document download, raw GraphQL and schema introspection.
- MCP server over stdio (`zerez mcp`, `zerez-mcp`, extra `zerez-client[mcp]`) with read-only
  tools for unit search, unit details, certificates, certificate chain, document links and norms.
