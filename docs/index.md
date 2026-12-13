# PlumbScout

Your supplier changed a price again. PlumbScout noticed.

PlumbScout watches a supplier's price list (a saved web page with a table, a CSV file, or an
allowlisted URL) and tells you which products were added, changed or removed, by how much, and
which of your alert rules fired. It runs on your computer: no account, no cloud, no telemetry.

```sh
pipx install plumbscout
plumbscout demo
```

![PlumbScout tour](screenshots/tour.gif)

## Start here

- [Quickstart](QUICKSTART.md): from install to your first price-change report, step by step.
- [Connect your agent](CONNECT_YOUR_AGENT.md): ask Claude, Cursor, VS Code or Codex about your price
  lists through the PlumbScout MCP server, or install the Claude Code plugin in one step.
- [The desktop app](DESKTOP_APP.md): the four screens, the keys, and the `?` guide.

## Guides

- [Watch a supplier and get alerted](WATCH_AND_ALERTS.md): alert rules, scheduled scans, Slack and Discord.
- [Reports](REPORTS.md): HTML, JSON, Markdown, JUnit, CSV and text.
- [GitHub Action](GITHUB_ACTION.md): scan on a schedule or check price-list pull requests in CI.
- [Config reference](../plumbscout/reference/config.md): every key of the config file.
- [Troubleshooting](TROUBLESHOOTING.md): exit codes, common errors and the FAQ.
- [Privacy](PRIVACY.md): every network request PlumbScout can make.
- [Benchmark](BENCHMARK.md): how fast it reads and compares price lists, measured.
- [Examples](https://github.com/plumbnote/plumbscout/tree/main/examples): runnable folders with data and commands.

## News

- [Blog](blog/index.md)

PlumbScout is MIT-licensed open source by [Plumbnote](https://plumbnote.com):
[source on GitHub](https://github.com/plumbnote/plumbscout).
