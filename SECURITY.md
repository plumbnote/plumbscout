# Security Policy

## Supported Versions

| Version | Supported |
| ------- | --------- |
| 1.x     | Yes       |
| < 1.0   | No        |

## Reporting a Vulnerability

If you discover a security vulnerability in PlumbScout, please report it privately via GitHub Security Advisories on the repository (`https://github.com/plumbnote/plumbscout/security/advisories/new`) rather than opening a public issue.

Please include:
- A clear description of the issue and affected component.
- Steps to reproduce or a minimal proof of concept.
- Any suggested mitigation or patch.

We aim to acknowledge reports within 72 hours and provide a fix or mitigation plan promptly.

## Security Design Guarantees

PlumbScout is built with the following defense-in-depth guarantees:

1. **Allowlist-only network retrieval**: Empty allowlists deny all network requests by default. Every HTTP redirect destination is validated against the allowlist and protocol (`http`/`https`) before any network contact occurs.
   Hosts that resolve to loopback, private (RFC 1918), link-local (cloud metadata), CGNAT or reserved addresses are refused even when allowlisted, unless the config sets `"allow_private_hosts": true`. The check resolves the name before connecting; it is not a defence against DNS rebinding by a hostile allowlisted supplier. IPv6 forms that carry an IPv4 address (IPv4-mapped, 6to4, NAT64, Teredo, IPv4-compatible) are unwrapped first. Every fetch has a timeout that also bounds the whole download (default 30 s) and a response size cap (default 10 MB).
2. **Scoped cache deletion**: `Retriever.clear_cache()` deletes only files matching the 64-character lowercase hex SHA-256 cache filename pattern (`^[0-9a-f]{64}\.json$`). Unrelated files in the selected directory are never removed.
3. **UUID snapshot storage**: Snapshot files are written atomically under UUID filenames so untrusted catalogue keys can never cause path traversal.
4. **Export sanitization**:
   - CSV exports neutralize spreadsheet formula injection (`=`, `+`, `-`, `@`, `\t`, `\r`).
   - HTML change reports escape all scraped keys, values, and titles with `html.escape`.
5. **HTTPS-only webhooks**: `plumbscout watch --webhook` accepts only `https://` URLs (plain `http://` is allowed only for `localhost`/`127.0.0.1`/`[::1]`), refuses `https://` targets that resolve to non-public addresses, does not follow redirects, sends a 10-second-timeout JSON POST, and never includes scraped page HTML. Payloads hold only counts, rule messages and unique keys; the source URL is sent without credentials or query string. Scraped text in the Slack/Discord message is escaped (`&`, `<`, `>`, and `@` broken with a zero-width space) and the payload sets `allowed_mentions: {"parse": []}`, so a hostile catalogue cannot ping `@everyone`, a channel or a role.
6. **Polite scheduling**: watch intervals have a 10-second floor, and allowlist, pacing and cache rules apply on every scheduled run.
7. **Fail-closed scans**: an unreachable, empty or structurally changed page raises an error and writes nothing to history; it is never recorded as "products removed". A scan missing more than half of the known products is rejected unless explicitly allowed.
8. **Zero secret leakage in PlumbCenter provider sync**: `plumbscout/providers.py` reads `~/.plumbnote/providers.json` in read-only mode, strips credentials/query strings from `base_url`, validates `key_env` as an environment variable name, filters `defaults`, and never stores or logs raw API keys.
