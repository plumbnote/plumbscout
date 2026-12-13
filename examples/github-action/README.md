# PlumbScout in GitHub Actions

Two workflows that use the [PlumbScout Action](../../docs/GITHUB_ACTION.md) (`action.yml` at the
root of this repository). Copy one into `.github/workflows/` of your own repository.

- [`price-watch.yml`](price-watch.yml): every morning, scan the supplier's price list, write the
  alerts and changes to the job summary, upload HTML, JSON, Markdown and JUnit reports, commit the
  new snapshot to `.history/`, and fail the run (GitHub emails you) when an alert fires.
  Needs `scout.json` with the supplier's domain in `"allowlist"`.
- [`pr-check.yml`](pr-check.yml): when a pull request changes `prices/supplier.csv`, compare it with
  the base branch, comment the result on the pull request, and fail the check on an alert.

`--fail-on-alert` is the pass/fail signal: the step fails on exit `1` (an alert) unless you set
`fail-on-alert: 'false'`, and always fails on `2` (input or config) and `3` (network or disk).
This repository runs the same Action on the example price lists in
[`.github/workflows/action.yml`](../../.github/workflows/action.yml).
