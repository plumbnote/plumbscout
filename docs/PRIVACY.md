# Privacy

PlumbScout runs on your computer. It has no account, no cloud service and no telemetry: it never
sends usage data, crash reports or identifiers anywhere. This page lists every network request it
can make. Nothing else leaves your computer.

## Requests PlumbScout makes

| When | To | What is sent |
|---|---|---|
| You `scan`, `diff` or `watch` a URL, or scan a URL in the desktop app | Only the domains in your config's `allowlist` (empty by default, which blocks all network access) | A `GET` of that URL with `User-Agent: PlumbScout/<version>`. Redirects are checked against the allowlist before they are followed. Local and private network addresses are refused unless you set `allow_private_hosts` |
| You pass `--webhook URL` to `watch` | That URL (`https://` only, `http://` only for localhost) | A JSON `POST` with the change counts, alerts and the catalogue URL with any credentials and query string removed |
| The desktop app starts (unless turned off), or you run `plumbscout check-update` | `api.github.com` | One `GET https://api.github.com/repos/plumbnote/plumbscout/releases/latest` with `User-Agent: plumbscout-updater`. No token, cookie, identifier or usage data. Redirects off api.github.com are refused. Nothing is downloaded: the app only shows a message in the status bar when a newer release exists |
| You run a one-line installer | GitHub (the installer and source archive) and PyPI (dependencies) | Ordinary downloads by pip, pipx or uv |

GitHub sees your IP address for the update check, as for any request; its privacy statement
applies to that request.

## Turning the update check off

- Desktop app: Help > Check for updates at startup.
- Anywhere: set the environment variable `PLUMBSCOUT_NO_UPDATE_CHECK=1`. Then the desktop app never
  checks and `plumbscout check-update` only says checks are turned off.

The command-line tools (`scan`, `diff`, `watch`, `mcp`, ...) never check for updates by themselves.
The update check runs on a background thread, so the app never waits for it, and it stays silent
when you are offline.

## What stays on your computer

- Snapshots (`history_dir`), the page cache (`cache_dir`) and reports: where your config says, by
  default next to the config file.
- Desktop app preferences: Qt `QSettings` (on Windows, the registry under `HKEY_CURRENT_USER\Software\Plumbnote\PlumbScout`).
- The MCP server (`plumbscout mcp`) reads the files your AI app names. It makes no network request
  at all; your AI app decides what it sends to its own provider.
- PlumbCenter provider sync only reads `~/.plumbnote/providers.json` and `settings.json`.

No AI model or third-party service is ever called by PlumbScout.
