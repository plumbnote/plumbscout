# GitHub Action

`plumbnote/plumbscout` is a GitHub Action. It installs PlumbScout from PyPI, runs `scan` or `diff`
with `--fail-on-alert`, writes HTML, JSON, Markdown and JUnit reports, adds the alerts and the
change table to the job summary, can comment the result on the pull request, and fails the step
when an alert fires.

> The Action needs a PlumbScout release newer than 1.2.0 (JUnit reports and repeated `--report`
> arrived after 1.2.0). Until that release is on PyPI, add
> `package: git+https://github.com/plumbnote/plumbscout@main`.

## Scan a supplier every morning

```yaml
on:
  schedule:
    - cron: "17 6 * * *"
permissions:
  contents: write
jobs:
  scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - uses: plumbnote/plumbscout@main
        with:
          source: https://supplier.example.com/price-list
          config: scout.json
```

`scout.json` needs the supplier's domain in `"allowlist"`. Commit the `.history/` folder after the
step so the next run compares with this one; the complete workflow, with the commit and a Slack
message, is [`examples/github-action/price-watch.yml`](https://github.com/plumbnote/plumbscout/blob/main/examples/github-action/price-watch.yml).

## Check price-list changes in pull requests

```yaml
      - uses: plumbnote/plumbscout@main
        with:
          command: diff
          old: ${{ runner.temp }}/supplier-base.csv
          new: prices/supplier.csv
          config: scout.json
          args: --max-rise 5
```

With `pull-requests: write`, the Action posts one comment on the pull request and updates it on
every push. Full workflow: [`examples/github-action/pr-check.yml`](https://github.com/plumbnote/plumbscout/blob/main/examples/github-action/pr-check.yml).

## Inputs

| Input | Default | Meaning |
|---|---|---|
| `command` | `scan` | `scan` (compare with the last snapshot and save one) or `diff` (two lists, no history) |
| `source` | | For `scan`: a file in the repository or an allowlisted `https://` URL |
| `old`, `new` | | For `diff`: the two price lists |
| `config` | | PlumbScout config JSON; empty uses SKU in column 0, price in column 1 |
| `args` | | Extra arguments, such as `--max-rise 5 --max-removed 1` or `--allow-mass-removal` |
| `out` | `plumbscout-report` | Folder for `report.html`, `report.json`, `report.md`, `junit.xml`, `output.txt` |
| `fail-on-alert` | `true` | Fail the step when an alert fires. `false` only reports |
| `summary` | `true` | Add the alerts and changes to the job summary |
| `comment` | `auto` | Comment on the pull request: `auto` (pull request events), `true` or `false` |
| `github-token` | `github.token` | Token for the comment |
| `upload` | `true` | Upload the report folder as an artifact |
| `artifact-name` | `plumbscout-report` | Artifact name; also keeps comments of several steps apart |
| `package` | `plumbscout` | What pip installs: pin with `plumbscout==X.Y.Z` |

## Outputs

| Output | Meaning |
|---|---|
| `alert` | `true` when an alert rule fired |
| `exit-code` | `0` no alert, `1` alert, `2` input or config error, `3` network or disk error |
| `report-dir` | The `out` folder |

A run that fails with `2` or `3` always fails the step, whatever `fail-on-alert` says: nothing was
compared and nothing was saved. Python 3.11 or later must be on the runner (`actions/setup-python`);
the Action works on Linux, Windows and macOS runners.

This repository tests the Action on every change in
[`.github/workflows/action.yml`](https://github.com/plumbnote/plumbscout/blob/main/.github/workflows/action.yml).
