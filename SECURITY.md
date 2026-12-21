# Security

Groundzero is a self-hosted app. It binds to `127.0.0.1` by default and, without
`server.auth_token`, refuses requests addressed to any other host name. If you
expose it through a proxy or tunnel, set `GZ_SERVER__AUTH_TOKEN` and read the
notes in [docs/CONFIG.md](docs/CONFIG.md).

Keys and tokens belong in the environment or `.env`, which is not tracked. The key for an API
server (`GZ_CHAT_API__KEY`) is sent only to the address set beside it; it is not stored in the
database, exports or backups, and no page or API response contains it.

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's **Report a vulnerability**
(Security → Advisories) so the report stays private until a fix is available.

Include the commit or version, how you run Groundzero, and the smallest steps
that reproduce the problem.
