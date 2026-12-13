"""Build the documentation website from docs/ (GitHub Pages; see .github/workflows/pages.yml).

    python scripts/build_site.py _site

Every docs/*.md becomes a page, docs/blog/*.md a blog post (front matter: title, date), and the
packaged config reference (plumbscout/reference/config.md) becomes configuration.html. Links between
these files become links between pages; links to other repository files go to GitHub. A link to a
page that does not exist fails the build. Needs the `markdown` package (pip install -e ".[dev]").
"""

from __future__ import annotations

import html
import posixpath
import re
import shutil
import sys
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
REPO_URL = "https://github.com/plumbnote/plumbscout"
NAV = [("index.html", "Home"), ("QUICKSTART.html", "Quickstart"), ("CONNECT_YOUR_AGENT.html", "Connect your agent"),
       ("DESKTOP_APP.html", "Desktop app"), ("GITHUB_ACTION.html", "GitHub Action"),
       ("TROUBLESHOOTING.html", "Troubleshooting"), ("BENCHMARK.html", "Benchmark"), ("blog/index.html", "Blog")]
STYLE = """
body{margin:0;font:16px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:#1f242b;background:#fbfaf6}
header{background:#1f242b;padding:12px 24px}header a{color:#f3efd9;margin-right:18px;text-decoration:none;font-size:14px}
header a.brand{color:#dbcf77;font-weight:700;font-size:16px}main{max-width:860px;margin:0 auto;padding:24px}
a{color:#7a5d00}pre{background:#1f242b;color:#f3efd9;padding:14px;border-radius:6px;overflow-x:auto}
code{font-family:Consolas,"SF Mono",monospace;font-size:14px}p code,li code,td code{background:#efe9cf;padding:1px 4px;border-radius:3px}
table{border-collapse:collapse;margin:16px 0}th,td{border:1px solid #ddd6b8;padding:6px 10px;text-align:left;vertical-align:top}
th{background:#f1ecd6}img{max-width:100%}blockquote{border-left:4px solid #dbcf77;margin:0;padding:4px 16px;background:#f6f2e0}
footer{max-width:860px;margin:0 auto;padding:24px;color:#6b6b6b;font-size:14px}
"""


def front_matter(text: str) -> "tuple[dict, str]":
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not match:
        return {}, text
    meta = dict(line.split(": ", 1) for line in match.group(1).splitlines() if ": " in line)
    return meta, text[match.end():]


def sources() -> "dict[str, str]":
    """Repository path (posix) of each source -> site path of its page."""
    pages = {f"docs/{p.name}": p.with_suffix(".html").name for p in DOCS.glob("*.md")}
    pages.update({f"docs/blog/{p.name}": f"blog/{p.stem}.html" for p in (DOCS / "blog").glob("*.md")})
    pages["plumbscout/reference/config.md"] = "configuration.html"
    return pages


def rewrite_links(body: str, source: str, page: str, pages: "dict[str, str]", errors: list) -> str:
    def fix(match: re.Match) -> str:
        attr, target = match.group(1), html.unescape(match.group(2))
        if re.match(r"^[a-z]+:|^#|^//", target):
            return match.group(0)
        path, _, anchor = target.partition("#")
        repo_path = posixpath.normpath(posixpath.join(posixpath.dirname(source), path))
        if repo_path in pages:
            new = posixpath.relpath(pages[repo_path], posixpath.dirname(page) or ".")
        elif repo_path.startswith("docs/") and (ROOT / repo_path).is_file():
            new = posixpath.relpath(repo_path[len("docs/"):], posixpath.dirname(page) or ".")  # images
        elif (ROOT / repo_path).exists():
            kind = "tree" if (ROOT / repo_path).is_dir() else "blob"
            new = f"{REPO_URL}/{kind}/main/{repo_path}"
        else:
            errors.append(f"{source}: broken link {target}")
            return match.group(0)
        return f'{attr}="{html.escape(new + ("#" + anchor if anchor else ""), quote=True)}"'
    return re.sub(r'(href|src)="([^"]+)"', fix, body)


def render(title: str, body: str, page: str) -> str:
    up = "../" * page.count("/")
    nav = "".join(f'<a href="{up}{href}">{label}</a>' for href, label in NAV)
    return (f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{html.escape(title)} - PlumbScout</title><style>{STYLE}</style></head><body>"
            f'<header><a class="brand" href="{up}index.html">PlumbScout</a>{nav}<a href="{REPO_URL}">GitHub</a></header>'
            f"<main>{body}</main><footer>PlumbScout is MIT-licensed open source by "
            f'<a href="https://plumbnote.com">Plumbnote</a>. '
            f'<a href="{up}PRIVACY.html">Privacy</a> · <a href="{REPO_URL}/issues">Issues</a></footer></body></html>\n')


def build(out: Path) -> "list[str]":
    """Write the site to ``out``; return the list of broken links (empty when all is well)."""
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    pages, errors, posts = sources(), [], []
    pages["docs/blog/index.md"] = "blog/index.html"  # generated below: the list of posts
    for source, page in pages.items():
        if not (ROOT / source).is_file():
            continue
        meta, text = front_matter((ROOT / source).read_text(encoding="utf-8"))
        body = markdown.markdown(text, extensions=["fenced_code", "tables", "toc"])
        body = rewrite_links(body, source, page, pages, errors)
        heading = re.search(r"^# (.+)$", text, re.M)
        title = meta.get("title") or (heading.group(1) if heading else page)
        if source.startswith("docs/blog/"):
            posts.append((meta.get("date", ""), title, page))
        (out / page).parent.mkdir(parents=True, exist_ok=True)
        (out / page).write_text(render(title, body, page), encoding="utf-8")
    items = "".join(f'<li>{date} - <a href="{posixpath.basename(page)}">{html.escape(title)}</a></li>'
                    for date, title, page in sorted(posts, reverse=True))
    (out / "blog").mkdir(exist_ok=True)
    (out / "blog" / "index.html").write_text(render("Blog", f"<h1>Blog</h1><ul>{items}</ul>", "blog/index.html"),
                                            encoding="utf-8")
    for folder in ("screenshots", "benchmark"):
        if (DOCS / folder).is_dir():
            shutil.copytree(DOCS / folder, out / folder)
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return errors


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    out = Path(args[0] if args else "_site")
    errors = build(out)
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        return 1
    print(f"Built {sum(1 for _ in out.rglob('*.html'))} pages in {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
