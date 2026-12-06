# Security

Groundzero is a self-hosted app. It binds to `127.0.0.1` by default and, without
`server.auth_token`, refuses requests addressed to any other host name. If you
expose it through a proxy or tunnel, set `GZ_SERVER__AUTH_TOKEN` and read the
notes in [docs/CONFIG.md](docs/CONFIG.md).

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's **Report a vulnerability**
(Security → Advisories) so the report stays private until a fix is available.

Include the commit or version, how you run Groundzero, and the smallest steps
that reproduce the problem.
