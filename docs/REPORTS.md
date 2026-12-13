# Reports

`scan`, `diff` and `watch` write a report with `--report FILE`. The file extension picks the format,
and `--report` can be given several times:

```sh
plumbscout diff old.html new.html --config scout.json --report changes.html --report changes.json --report changes.md --report junit.xml
```

| Extension | Format | For |
|---|---|---|
| `.html` | Self-contained page: counts, colour-coded table, price deltas and % | People: open in a browser or attach to an email |
| `.json` | Every row with its old and new data, changed fields and price deltas | Scripts and other tools |
| `.md` | GitHub-flavoured Markdown table | Job summaries, pull request comments, wikis |
| `.xml` | JUnit XML: one failing test case per alert rule that fired, one passing case per changed product | CI test dashboards (GitHub, GitLab, Jenkins, Azure DevOps) |
| `.csv` | One row per change | Spreadsheets |
| `.txt` | The same text the terminal shows | Logs and email bodies |

Reports are written before the snapshot is saved and before anything is printed: if a report cannot
be written, the scan fails (exit 3) and the change is reported again next time.

Scraped text is never trusted: HTML reports escape everything, Markdown neutralises links and
markup, CSV cells that start like a spreadsheet formula are made inert, and the JUnit file drops
characters XML cannot hold.

## JUnit in CI

The JUnit report passes when no alert rule fired. With an alert:

```xml
<testsuite name="PlumbScout price changes" tests="4" failures="2" errors="0">
  <testcase classname="plumbscout.alerts" name="max_removed_count"><failure type="critical" message="1 item(s) removed (threshold: &gt;= 1): A-400">...</failure></testcase>
  <testcase classname="plumbscout.alerts" name="max_price_increase_pct"><failure type="critical" message="A-200.price increased by +24.00% (threshold: &gt;= +10.0%)">...</failure></testcase>
  <testcase classname="plumbscout.changed" name="A-200"/>
  <testcase classname="plumbscout.removed" name="A-400"/>
</testsuite>
```

Try it with [`examples/junit-for-ci`](https://github.com/plumbnote/plumbscout/tree/main/examples/junit-for-ci).
The [GitHub Action](GITHUB_ACTION.md) writes all four main formats on every run.

## From the desktop app

The Price Diff screen has Export Diff JSON, CSV, Markdown and HTML buttons, and the History screen
exports every snapshot as JSON or CSV. From the command line: `plumbscout history --config scout.json --json`
or `--csv`.
