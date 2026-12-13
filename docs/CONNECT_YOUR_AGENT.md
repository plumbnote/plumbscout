# Connect your agent

PlumbScout includes a local MCP server: `plumbscout mcp` speaks JSON-RPC over stdin and stdout.
Your AI app starts it on your computer; nothing goes over the network. Its tools only read files
on your computer: they never fetch a URL, send a webhook or write to a snapshot history.

## Claude Code: the plugin (one step)

```sh
claude plugin install plumbscout --marketplace plumbnote/plumbscout
```

Or inside Claude Code: `/plugin install plumbscout --marketplace plumbnote/plumbscout`.
This adds the PlumbScout MCP server and the PlumbScout skill. The plugin starts the server with
`uvx plumbscout mcp`, so it needs [uv](https://docs.astral.sh/uv/); the first start downloads
PlumbScout from PyPI (about 20 seconds). Without uv, use `plumbscout mcp setup --client claude-code`
below instead.

## Every app: `plumbscout mcp setup`

With PlumbScout installed (`pipx install plumbscout`):

| App | Command | What it does |
|---|---|---|
| Claude Desktop | `plumbscout mcp setup --client claude-desktop` | Adds `plumbscout` to `claude_desktop_config.json`; restart Claude |
| Cursor | `plumbscout mcp setup --client cursor` | Adds it to `~/.cursor/mcp.json` |
| Gemini CLI | `plumbscout mcp setup --client gemini` | Adds it to `~/.gemini/settings.json` |
| VS Code | `plumbscout mcp setup --client vscode` | Prints the `.vscode/mcp.json` entry |
| Claude Code | `plumbscout mcp setup --client claude-code` | Prints the `claude mcp add` command |
| Codex | `plumbscout mcp setup --client codex` | Prints the `codex mcp add` command |
| OpenCode | `plumbscout mcp setup --client opencode` | Prints the `opencode mcp add` command |

`plumbscout mcp setup` alone lists these and changes nothing. Add `--print` to see an entry
without writing any file. A config file that exists keeps its other servers and is backed up to
`<file>.bak` first.

Any other MCP client: run `plumbscout mcp` as a stdio server. The [MCP Registry](https://registry.modelcontextprotocol.io)
lists it as `io.github.plumbnote/plumbscout` (from the next release).

## What the agent gets

Tools:

| Tool | What it does |
|---|---|
| `extract_prices(path, config?)` | Products and prices in a saved `.html` or `.csv` price list, plus unreadable rows |
| `compare_price_lists(old, new, config?)` | Added, removed and changed products with amounts and percentages, and the alerts |
| `show_history(config, limit?)` | A config's latest snapshots and what changed between them (read-only) |
| `run_demo()` | Runs the offline demo in a temporary folder and returns the sample file paths |
| `get_reference(topic, example?)` | The reference material below, for apps that only support tools |

Resources: `plumbscout://docs/config` (config reference), `plumbscout://schema/config` (config JSON
Schema), `plumbscout://docs/skill` (how an agent should use PlumbScout), `plumbscout://docs/guide`
(the step-by-step guide) and `plumbscout://examples/{name}` (one ready config per built-in layout).

Prompts: `compare_supplier_lists` (what changed between two files), `map_new_supplier` (check a new
supplier's file is read right and propose a config) and `price_history_report` (summarise a tracked
supplier's history).

The server also sends `instructions` on `initialize`, telling the agent the typical order of calls.

## The Claude skill

```sh
plumbscout skill install
```

copies the PlumbScout skill to `~/.claude/skills/plumbscout/`; Claude Code picks it up in the next
session. For Claude.ai or Claude Desktop, zip the folder that `plumbscout skill path` prints and
upload it as a skill in Claude's settings. The plugin above already includes it.

## Try it without an AI app

[`examples/mcp-client`](https://github.com/plumbnote/plumbscout/tree/main/examples/mcp-client)
starts the server and calls it the way an AI app does:

```sh
cd examples/mcp-client
python client.py
```

ChatGPT and Grok only connect to MCP servers on the internet, which PlumbScout does not offer.
