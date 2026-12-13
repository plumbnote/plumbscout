# A CI gate with exit codes and JUnit reports

`before.csv` is last month's price list. `after-small-rise.csv` raises one price by 8%;
`after-big-change.csv` raises it by 24% and drops a product. Without a config, PlumbScout reads
the SKU from column 0 and the price from column 1, and the default rules alert on a removed product.

```sh
plumbscout diff before.csv after-small-rise.csv --max-rise 10 --report out/junit.xml --report out/report.md --fail-on-alert
plumbscout diff before.csv after-big-change.csv --max-rise 10 --report out/junit.xml --report out/report.md --fail-on-alert
```

The first exits `0`; the second exits `1` (an alert fired) and `out/junit.xml` holds one failing
test case per alert rule, which CI test dashboards (GitHub, GitLab, Jenkins, Azure DevOps) show:

```xml
<testcase classname="plumbscout.alerts" name="max_removed_count"><failure type="critical" message="1 item(s) removed (threshold: &gt;= 1): A-400">...
<testcase classname="plumbscout.alerts" name="max_price_increase_pct"><failure type="critical" message="A-200.price increased by +24.00% (threshold: &gt;= +10.0%)">...
```

Exit codes: `0` no alert, `1` alert (only with `--fail-on-alert`), `2` a problem with the input or
config, `3` the network or disk. `--report` takes `.html`, `.json`, `.md`, `.csv`, `.txt` or `.xml`
(JUnit) and can be repeated.
