# Watch a supplier and get alerted

## Alert rules

A rule fires when a scan or diff finds a change past its threshold:

| Rule | Config key (`"alerts"` block) | Flag | Default |
|---|---|---|---|
| Price rose by at least N% | `max_price_increase_pct` | `--max-rise N` | 10 |
| Price dropped by at least N% | `max_price_decrease_pct` | `--max-drop N` | 20 |
| At least N products removed | `max_removed_count` | `--max-removed N` | 1 |
| At least N products added | `max_added_count` | `--max-added N` | off |

`null` in the config or `0` on the command line turns a rule off. Flags override the config for one
run. Three alerts are always on: a currency change in a price cell, a price that disappears, and a
scan in which more than half of the known products (at least 5) change price at once (usually a
currency or VAT switch, or a shifted column).

```json
{
  "alerts": {
    "max_price_increase_pct": 10,
    "max_price_decrease_pct": 20,
    "max_removed_count": 1,
    "max_added_count": null
  }
}
```

Alerts print as `ALERT [critical] ...` or `ALERT [warning] ...` on stderr. They change the exit code
only with `--fail-on-alert` (exit `1`), so a script or CI job can stop on them.

## Scan on a schedule with `watch`

```sh
plumbscout watch https://supplier.example.com/prices --config scout.json --every 6h --max-rise 5 --webhook https://hooks.slack.com/services/XXX
```

- `--every` takes `30s`, `15m`, `6h` or `1d`; the minimum is 10 seconds.
- `--max-runs N` stops after N scans (cron or CI); without it, `watch` runs until Ctrl-C (exit 130).
- `--fail-on-alert` stops at the first alert and exits `1`.
- `--report latest.md` rewrites the report after every run; repeat `--report` for several formats.
- `--keep N` keeps only the newest N snapshots (default: keep all).
- `scan` and `watch` always fetch the live page. `--offline` re-reads the cached copy instead.

Each run prints one line, for example
`[2026-12-13T06:00:00+00:00] run 1: added=0 changed=2 removed=0 alerts=1 (webhook sent)`.

## Webhooks (Slack, Discord, anything that takes JSON)

`--webhook URL` posts to Slack, Discord or any JSON receiver. The payload carries `text` (Slack),
`content` (Discord) and structured `counts` and `alerts`. `--notify-on alerts|changes|always`
(default `alerts`) sets when it fires.

- Webhooks must be `https://` (`http://` only for localhost), may not point at private addresses,
  and redirects are not followed. Keep the URL out of committed files: it is a secret.
- If a scan fails (site down, layout changed), the webhook gets one "scan FAILED" message and one
  more when it works again, whatever `--notify-on` says.
- A change whose webhook could not be delivered is not saved, so the next run reports it again.

## Without a computer that stays on

Run the scan on GitHub's servers every morning with the [GitHub Action](GITHUB_ACTION.md), or put
`plumbscout scan ... --fail-on-alert` in cron or Windows Task Scheduler: it exits `1` on an alert,
`2` when the input or config needs fixing, and `3` when the network or disk failed.
