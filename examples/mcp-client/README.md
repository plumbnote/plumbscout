# Drive the MCP server like an AI app

`client.py` starts `plumbscout mcp` (the local MCP server Claude, Cursor or VS Code start), sends
JSON-RPC over stdin and stdout, lists the tools, prompts and resources, and calls
`compare_price_lists` on the files in [`../diff-two-price-lists`](../diff-two-price-lists/).

```sh
python client.py
```

```text
Connected to plumbscout 1.2.0
Tools:     extract_prices, compare_price_lists, show_history, run_demo, get_reference
Prompts:   compare_supplier_lists, map_new_supplier, price_history_report
Resources: plumbscout://docs/config, plumbscout://schema/config, plumbscout://docs/skill, plumbscout://docs/guide ...

compare_price_lists counts: {'added': 1, 'changed': 3, 'removed': 1, 'unchanged': 2, 'total': 6}
  alert [critical] 1 item(s) removed (threshold: >= 1): FLUX-250
  ...
```

Run it with a Python that has PlumbScout installed.
To connect a real AI app instead, see [Connect your agent](../../docs/CONNECT_YOUR_AGENT.md).
