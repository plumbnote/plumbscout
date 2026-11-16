# PlumbScout

![PlumbScout — Catch changes in a catalogue](assets/logo.png)

![web-data](https://img.shields.io/badge/web--data-DBCF77?style=flat-square) ![structured-data](https://img.shields.io/badge/structured--data-DBCF77?style=flat-square) ![change-detection](https://img.shields.io/badge/change--detection-DBCF77?style=flat-square)

**Structured extraction and change detection.** A supplier changes one price on a catalogue page. Extract the rows from a saved HTML table, validate the prices, and compare them with the previous snapshot.

## See it run

![Animated terminal output from the included PlumbScout demo](assets/preview.gif)

From the repository root, run the preview with Python 3.8 or newer. It uses the standard library and a local fixture.

```sh
python demo/run.py
```

<details>
<summary>Read the demo output</summary>

```text
P-14: 24.00 EUR
  Changed: 26.00 -> 24.00 EUR
P-20: 32.50 EUR
```

</details>

## Explore the fixture

Read a saved catalogue → Check product prices → Identify a price change.

Change P-20’s current price in the saved table and rerun the comparison. The preview handles the fixture’s well-formed two-column table and existing SKUs.

[Edit the sample input](demo/fixture.json) · [Inspect the demo source](demo/run.py)

## Roadmap

The repository currently contains the standalone preview. Planned milestones follow in implementation order.

- [ ] **Configurable extraction** — Map page elements to a declared output schema.
- [ ] **Permitted page retrieval** — Add source allowlists, request pacing and cache support.
- [ ] **Snapshot history** — Export JSON or CSV and distinguish added, changed and removed records.

Built by [Plumbnote](https://plumbnote.com).
