"""Permitted page retrieval with allowlists, redirect checks, pacing, and disk cache/offline support."""

import time
import hashlib
import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Optional, Set
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse

from .config import RetrievalConfig


logger = logging.getLogger(__name__)


class RetrievalError(Exception):
    """Raised when page retrieval fails."""
    pass


class _ValidatingRedirectHandler(HTTPRedirectHandler):
    """Redirect handler that validates the destination domain before any network contact.

    urlopen auto-follows redirects, so we hook into redirect_request to validate each
    destination before super() builds the outgoing Request for that hop.
    """

    def __init__(self, allowlist: Set[str], max_redirects: int, retriever: "Retriever"):
        self.allowlist = allowlist
        self.max_redirects = max_redirects
        self._retriever = retriever
        self._redirect_count = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Validate newurl BEFORE any network request to this URL
        parsed = urlparse(newurl)
        domain = parsed.hostname or ""
        scheme = parsed.scheme.lower()
        if scheme not in ("http", "https"):
            raise RetrievalError(f"Unsupported protocol for redirect: {scheme}")
        if not domain or domain not in self.allowlist:
            raise RetrievalError(f"Redirect to non-allowed domain: {domain}")

        self._redirect_count += 1
        if self._redirect_count > self.max_redirects:
            raise RetrievalError(f"Too many redirects (max {self.max_redirects})")

        # Apply pacing before the actual redirected request
        self._retriever._pace_before_request()
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Retriever:
    """Fetches pages only from allowed sources with pacing and disk cache."""

    def __init__(self, config: RetrievalConfig) -> None:
        self.config = config
        self._last_request_time = 0.0  # monotonic time of last actual request
        self._cache_dir = Path(config.cache_dir) if config.cache_dir else None
        if self._cache_dir:
            self._cache_dir.mkdir(parents=True, exist_ok=True)

        # Build opener with validating redirect handler
        self._redirect_handler = _ValidatingRedirectHandler(set(config.allowlist), config.max_redirects, self)
        self._opener = build_opener(self._redirect_handler)

    # ------------------------------------------------------------------
    # Pacing helper – called before every actual network request
    # ------------------------------------------------------------------
    def _pace_before_request(self) -> None:
        """Enforce pacing delay before any actual network request (including redirects)."""
        if self.config.pacing_delay > 0:
            elapsed = time.monotonic() - self._last_request_time
            if elapsed < self.config.pacing_delay:
                time.sleep(self.config.pacing_delay - elapsed)
        self._last_request_time = time.monotonic()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def fetch(self, url: str, offline: bool = False, refresh: bool = False) -> str:
        """Fetch content from a URL.

        Args:
            url: Target URL.
            offline: If True, only use cached content; raise if missing.
            refresh: If True, bypass cache and fetch fresh even if cached exists.

        Returns:
            HTML content as string.

        Raises:
            RetrievalError: on network errors, disallowed domains, or missing cache.
        """
        # Reset redirect count for this fetch
        self._redirect_handler._redirect_count = 0

        parsed = urlparse(url)
        domain = parsed.hostname or ""
        scheme = parsed.scheme.lower()

        # Protocol validation
        if scheme not in ("http", "https"):
            raise RetrievalError(f"Unsupported protocol: {scheme}")

        # Allowlist check (empty allowlist denies network)
        if not self.config.allowlist:
            raise RetrievalError("Empty allowlist denies network access")
        if domain not in self.config.allowlist:
            raise RetrievalError(f"Domain not in allowlist: {domain}")

        cache_key = self._cache_key(url)

        # Offline mode: only use cache
        if offline:
            if self._cache_dir:
                cached = self._read_cache(cache_key)
                if cached is not None:
                    return cached["content"]
                else:
                    raise RetrievalError("Offline mode and no cached content available")
            else:
                raise RetrievalError("Offline mode not supported (no local filesystem access)")

        # Cache hit unless refresh requested
        if not refresh:
            cached = self._read_cache(cache_key)
            if cached is not None:
                logger.info("Using cached content for %s", url)
                return cached["content"]

        # Actual request
        self._pace_before_request()  # pacing and time recording
        req = Request(url, headers={"User-Agent": "PlumbScout/0.1"})
        try:
            with self._opener.open(req, timeout=30) as response:
                final_url = response.geturl()
                # Content type and charset
                content_type = response.headers.get("Content-Type", "")
                charset = "utf-8"
                if "charset=" in content_type:
                    charset = content_type.split("charset=")[-1].strip()
                raw = response.read()
                content = raw.decode(charset, errors="replace")
        except HTTPError as e:
            raise RetrievalError(f"HTTP {e.code} fetching {url}: {e.reason}")
        except URLError as e:
            raise RetrievalError(f"Failed to fetch {url}: {e.reason}")

        # Write cache after successful read
        if self._cache_dir:
            self._write_cache(cache_key, {"content": content, "url": url, "fetched_at": datetime.utcnow().isoformat()})

        return content

    # ------------------------------------------------------------------
    # Cache helpers
    # ------------------------------------------------------------------
    def _cache_key(self, url: str) -> str:
        """Generate a stable cache key from URL (SHA‑256 hex)."""
        return hashlib.sha256(url.encode("utf-8")).hexdigest() + ".json"

    def _read_cache(self, key: str) -> Optional[dict]:
        """Read cached entry for key, or None if missing."""
        if not self._cache_dir:
            return None
        path = self._cache_dir / key
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None

    def _write_cache(self, key: str, data: dict) -> None:
        """Write JSON entry to cache directory."""
        if not self._cache_dir:
            return
        path = self._cache_dir / key
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    _CACHE_FILE_RE = re.compile(r"^[0-9a-f]{64}\.json$")

    def clear_cache(self) -> int:
        """Remove only PlumbScout cache entries (64-hex SHA-256 .json files) from cache_dir.

        Unrelated files in the directory are never deleted. Returns the number of removed files.
        """
        removed = 0
        if self._cache_dir and self._cache_dir.exists():
            for f in self._cache_dir.iterdir():
                if f.is_file() and self._CACHE_FILE_RE.fullmatch(f.name):
                    f.unlink()
                    removed += 1
        return removed

