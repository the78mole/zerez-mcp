# Security Policy

## Supported versions

zerez-client is maintained by one person in their spare time. Security fixes are made for the
latest release only.

| Version | Supported |
|---|---|
| latest release on PyPI and `main` | yes |
| older releases | no, please upgrade |

## Reporting a vulnerability

Please **do not open public issues, discussions or pull requests** for security vulnerabilities.

Report them privately through
[Report a vulnerability](https://github.com/the78mole/zerez-mcp/security/advisories/new) (GitHub
private vulnerability reporting). Helpful details:

- the affected version or commit,
- a description of the vulnerability and its impact,
- steps to reproduce,
- a suggested fix, if you have one.

## What you can expect

- An acknowledgement within **7 days**.
- A first assessment within **14 days**.
- A fix as quickly as a one-person project allows. The advisory shows the current status.
- The advisory is published after the fix. You are credited if you wish.

There is no bug bounty programme.

## Scope

In scope is the code in this repository: the `zerez` package, its CLI, its tests and the GitHub
Actions workflows. The client processes responses from a remote service and writes downloaded
files to disk; for example path traversal through file names from the backend, or crashes and
hangs on crafted responses, are in scope.

Out of scope:

- The ZEREZ register itself (zerez.net and its backend). Report issues there to its operator.
- Already published advisories for dependencies (httpx). A pointer to the advisory can be an
  ordinary issue.
