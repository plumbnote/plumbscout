"""Top-level PyInstaller entrypoint for PlumbScout: the desktop app, plus the agent commands.

`PlumbScout.exe mcp` (MCP server on stdio) and `PlumbScout.exe skill path|install` run the CLI;
anything else opens the desktop app.
"""

import sys


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if args[:1] in (["mcp"], ["skill"]):
        from plumbscout.cli import main as cli_main
        return cli_main(args)
    from plumbscout.gui import main as gui_main
    return gui_main(args)


if __name__ == "__main__":
    raise SystemExit(main())
