"""Check GitHub Releases for a newer PlumbScout (the approach of PlumbCenter's updater).

One unauthenticated GET to ``https://api.github.com/repos/plumbnote/plumbscout/releases/latest``.
Nothing is sent beyond that request itself: no token, no cookie, no identifier, no usage data;
the only header PlumbScout sets is ``User-Agent: plumbscout-updater``. Redirects off
api.github.com are refused. Nothing is downloaded or installed: the result is a message with
the release page's URL.

Turned off by ``PLUMBSCOUT_NO_UPDATE_CHECK=1`` or, in the desktop app, by
Help > Check for Updates at Startup.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, Optional, Tuple
from urllib.parse import urlsplit

from . import __version__

REPO = "plumbnote/plumbscout"
API_HOST = "api.github.com"
LATEST_URL = f"https://{API_HOST}/repos/{REPO}/releases/latest"
ENV_DISABLE = "PLUMBSCOUT_NO_UPDATE_CHECK"
_UA = "plumbscout-updater"
_VER = re.compile(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?")


class UpdaterError(Exception):
    """The check could not be completed (offline, rate-limited, bad answer)."""


@dataclass(frozen=True)
class UpdateResult:
    current: str
    latest: Optional[str]  # None when no release is published
    url: Optional[str]

    @property
    def update_available(self) -> bool:
        return is_newer(self.latest, self.current)

    def message(self) -> str:
        if self.latest is None:
            return f"PlumbScout {self.current}: no release is published yet."
        if self.update_available:
            return f"PlumbScout {self.latest} is available (you have {self.current}): {self.url}"
        return f"PlumbScout {self.current} is up to date (latest release {self.latest})."


def disabled_by_env(environ=None) -> bool:
    """True when PLUMBSCOUT_NO_UPDATE_CHECK is set to anything but "", "0" or "false"."""
    value = (os.environ if environ is None else environ).get(ENV_DISABLE, "")
    return value.strip().lower() not in ("", "0", "false", "no")


def parse_version(text: Optional[str]) -> Optional[Tuple[int, int, int]]:
    """'v1.2.3', '1.2', '1.2.3rc1' -> (1, 2, 3); None when there is no number."""
    m = _VER.search(str(text or "").strip().lstrip("vV"))
    return tuple(int(g) if g else 0 for g in m.groups()) if m else None  # type: ignore[return-value]


def is_newer(latest: Optional[str], current: Optional[str]) -> bool:
    a, b = parse_version(latest), parse_version(current)
    return a is not None and b is not None and a > b


class _SameHostRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parts = urlsplit(newurl)
        if parts.scheme != "https" or (parts.hostname or "").lower() != API_HOST:
            raise UpdaterError(f"refusing redirect to {parts.hostname or 'unknown host'}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_latest(timeout: float = 5.0) -> Tuple[Optional[str], Optional[str]]:
    """(version, release page URL) of the latest published release; (None, None) when there is none."""
    req = urllib.request.Request(LATEST_URL, headers={"Accept": "application/vnd.github+json", "User-Agent": _UA})
    try:
        with urllib.request.build_opener(_SameHostRedirect()).open(req, timeout=timeout) as resp:
            data = json.loads(resp.read(1_000_000).decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None, None
        raise UpdaterError(f"GitHub returned HTTP {exc.code}") from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise UpdaterError(f"could not reach GitHub: {exc}") from exc
    tag = data.get("tag_name") if isinstance(data, dict) else None
    if not tag:
        return None, None
    return str(tag).lstrip("vV"), str(data.get("html_url") or f"https://github.com/{REPO}/releases/latest")


def check(fetcher: Optional[Callable[[], Tuple[Optional[str], Optional[str]]]] = None,
          current: str = __version__) -> UpdateResult:
    """Compare the installed version with the latest release. Raises UpdaterError when offline."""
    latest, url = (fetcher or fetch_latest)()
    return UpdateResult(current=current, latest=latest, url=url)
