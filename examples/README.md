# PlumbScout examples

Each folder is one complete example: the price lists, the config, and a README with the exact
command. Run them from inside the folder after installing PlumbScout (`pipx install plumbscout`).
Nothing here touches the network.

| Example | What it shows | Command |
|---|---|---|
| [diff-two-price-lists](diff-two-price-lists/) | Compare two saved CSV price lists and write an HTML report | `plumbscout diff old.csv new.csv --config scout.json --report out/changes.html` |
| [scan-and-history](scan-and-history/) | Snapshot a supplier page twice; the second scan reports the change | `plumbscout scan week1.html --config scout.json` |
| [junit-for-ci](junit-for-ci/) | Exit codes and JUnit/Markdown reports for a CI gate | `plumbscout diff before.csv after-big-change.csv --max-rise 10 --report out/junit.xml --fail-on-alert` |
| [currencies](currencies/) | European number format and a currency switch | `plumbscout diff januar.html februar.html --config scout.json` |
| [mcp-client](mcp-client/) | Drive the MCP server over stdio like an AI app does | `python client.py` |
| [github-action](github-action/) | Scheduled price watch and pull request checks with the PlumbScout Action | copy a workflow into `.github/workflows/` |

`tests/test_examples.py` runs every command above in CI, so they stay correct.
Generated files go to `out/` and `history/`, which git ignores; delete them to start over.
