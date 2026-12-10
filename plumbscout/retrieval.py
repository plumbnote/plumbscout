"""Permitted page retrieval with allowlists, redirect checks, pacing, and disk cache/offline support."""

import time
import hashlib
import ipaddress
import json
import logging
import re
import socket
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Set
from urllib.request import Request, build_opener, HTTPRedirectHandler
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse, urlunparse

from . import __version__
from .config import RetrievalConfig, normalize_host


logger = logging.getLogger(__name__)


class RetrievalError(Exception):
    """Raised when page retrieval fails (network, server or I/O: CLI exit code 3)."""
    pass


class RetrievalPolicyError(RetrievalError):
    """The config or flags refuse the fetch (allowlist, protocol, private host, --offline): exit code 2."""


def redact_url(url: str) -> str:
    """Drop credentials and the query string so URLs are safe to log or send to a webhook."""
    try:
        parts = urlparse(url)
        if not parts.scheme or not parts.hostname:
            return url
        host = parts.hostname + (f":{parts.port}" if parts.port else "")
        return urlunparse((parts.scheme, host, parts.path, "", "", ""))
    except ValueError:
        return "<invalid url>"


_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_IPV4_COMPATIBLE = ipaddress.ip_network("::/96")


def _with_embedded_ipv4(address) -> list:
    """The address plus any IPv4 address an IPv6 transition format carries inside it.

    ``::ffff:10.0.0.1``, ``2002:0a00:0001::`` (6to4), ``64:ff9b::10.0.0.1`` (NAT64) and
    ``::10.0.0.1`` all reach 10.0.0.1, so each must pass the same public-address test.
    """
    if address.version == 4:
        return [address]
    if address.ipv4_mapped:
        return [address.ipv4_mapped]
    found = [address]
    if address.sixtofour:
        found.append(address.sixtofour)
    if address.teredo:
        found.extend(address.teredo)
    if address in _NAT64 or (address in _IPV4_COMPATIBLE and int(address) > 1):
        found.append(ipaddress.ip_address(int(address) & 0xFFFFFFFF))
    return found


def assert_public_host(host: str, port: int = 443) -> None:
    """Raise RetrievalError when ``host`` resolves to a non-public address.

    Blocks loopback, private (RFC 1918), link-local (cloud metadata at
    169.254.169.254), CGNAT, multicast and reserved ranges, so an allowlisted or
    webhook hostname cannot be pointed at the local network.
    shortcut: resolve-then-connect leaves a DNS-rebinding window, pin the resolved IP if this ever runs server-side.
    """
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise RetrievalError(f"Cannot resolve host {host}: {exc}") from exc
    for info in infos:
        address = ipaddress.ip_address(info[4][0].split("%")[0])
        if not all(candidate.is_global for candidate in _with_embedded_ipv4(address)):
            raise RetrievalPolicyError(
                f"Host {host} resolves to a non-public address ({address}); "
                f"set \"allow_private_hosts\": true in the config to scan your own network"
            )


class _ValidatingRedirectHandler(HTTPRedirectHandler):
    """Redirect handler that validates the destination domain before any network contact.

    urlopen auto-follows redirects, so we hook into redirect_request to validate each
    destination before super() builds the outgoing Request for that hop.
    """

    def __init__(self, allowlist: Set[str], max_redirects: int, retriever: "Retriever"):
        self.allowlist = allowlist
        self.max_redirects = max_redirects
        self.max_redirections = max_redirects + 1  # the stdlib's own cap (10) would win otherwise
        self._retriever = retriever
        self._redirect_count = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Validate newurl BEFORE any network request to this URL
        parsed = urlparse(newurl)
        domain = normalize_host(parsed.hostname or "")
        scheme = parsed.scheme.lower()
        if scheme not in ("http", "https"):
            raise RetrievalPolicyError(f"Unsupported protocol for redirect: {scheme}")
        if scheme == "http" and urlparse(getattr(req, "full_url", "")).scheme.lower() == "https":
            raise RetrievalError(f"Refused redirect from https to plain http: {redact_url(newurl)}")
        if not domain or domain not in self.allowlist:
            raise RetrievalPolicyError(f"Redirect to non-allowed domain: {domain}")
        self._retriever._check_host(parsed)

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
        self.last_from_cache = False  # True when the last fetch() was served from disk
        self._cache_dir = Path(config.cache_dir) if config.cache_dir else None

        # Build opener with validating redirect handler
        # Normalised here too: a RetrievalConfig built in code skips from_dict.
        self._allowlist = {normalize_host(h) for h in config.allowlist} - {""}
        self._redirect_handler = _ValidatingRedirectHandler(self._allowlist, config.max_redirects, self)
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

    def _check_host(self, parsed) -> None:
        if not self.config.allow_private_hosts:
            assert_public_host(parsed.hostname or "", parsed.port or (443 if parsed.scheme == "https" else 80))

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
        self.last_from_cache = False

        parsed = urlparse(url)
        domain = normalize_host(parsed.hostname or "")
        scheme = parsed.scheme.lower()

        # Protocol validation
        if scheme not in ("http", "https"):
            raise RetrievalPolicyError(f"Unsupported protocol: {scheme}")

        # Allowlist check (empty allowlist denies network)
        if not self._allowlist:
            raise RetrievalPolicyError(
                f"{domain} cannot be fetched: the allowlist is empty, so no site may be fetched. "
                f'Add it to "allowlist" in your config (for example "allowlist": ["{domain}"]), '
                "or scan a saved copy of the page instead."
            )
        if domain not in self._allowlist:
            raise RetrievalPolicyError(
                f"Domain not in allowlist: {domain} (allowlist: {', '.join(sorted(self._allowlist))}; "
                f"subdomains such as www. must be listed separately)"
            )

        cache_key = self._cache_key(url)

        # Offline mode: only use cache
        if offline:
            if self._cache_dir:
                cached = self._read_cache(cache_key)
                if cached is not None:
                    self.last_from_cache = True
                    return cached["content"]
                else:
                    raise RetrievalPolicyError(
                        "Offline mode and no cached content available for this URL: "
                        "run the same command once without --offline to fill the cache"
                    )
            else:
                raise RetrievalPolicyError("Offline mode not supported (no local filesystem access)")

        # Cache hit unless refresh requested
        if not refresh:
            cached = self._read_cache(cache_key)
            if cached is not None:
                logger.info("Using cached content for %s", redact_url(url))
                self.last_from_cache = True
                return cached["content"]

        # Actual request
        self._pace_before_request()  # pacing and time recording
        self._check_host(parsed)
        req = Request(url, headers={"User-Agent": f"PlumbScout/{__version__}"})
        safe_url = redact_url(url)
        limit = self.config.max_response_bytes
        try:
            with self._opener.open(req, timeout=self.config.timeout) as response:
                # The socket timeout is per read, so a server trickling one byte a second would
                # never trip it: read in pieces against one deadline for the whole body.
                deadline = time.monotonic() + self.config.timeout
                chunks, size = [], 0
                while True:
                    chunk = response.read1(65536)
                    if not chunk:
                        break
                    chunks.append(chunk)
                    size += len(chunk)
                    if size > limit:
                        raise RetrievalError(f"Response from {safe_url} is larger than {limit} bytes")
                    if time.monotonic() > deadline:
                        raise RetrievalError(
                            f"Response from {safe_url} did not finish within {self.config.timeout:g} seconds"
                        )
                raw = b"".join(chunks)
                charset = response.headers.get_content_charset()
                try:
                    content = raw.decode(charset, errors="replace") if charset else decode_html(raw)[0]
                except LookupError:  # server sent an unknown charset name
                    content = decode_html(raw)[0]
        except HTTPError as e:
            raise RetrievalError(f"HTTP {e.code} fetching {safe_url}: {e.reason}")
        except URLError as e:
            raise RetrievalError(f"Failed to fetch {safe_url}: {e.reason}")
        except (OSError, HTTPException) as e:  # read timeouts, resets, truncated bodies
            raise RetrievalError(f"Failed to fetch {safe_url}: {str(e) or type(e).__name__}")
        if not content.strip():
            raise RetrievalError(f"Empty response from {safe_url}")

        # Write cache after successful read
        if self._cache_dir:
            # The URL may carry a token in its query string; the cache file must not.
            fetched_at = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
            self._write_cache(cache_key, {"content": content, "url": redact_url(url), "fetched_at": fetched_at})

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
        self._cache_dir.mkdir(parents=True, exist_ok=True)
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


_META_CHARSET_RE = re.compile(rb"""<meta[^>]+charset\s*=\s*["']?\s*([A-Za-z0-9_.:-]+)""", re.IGNORECASE)


def decode_html(raw: bytes) -> "tuple[str, Optional[str]]":
    """Decode a saved web page: UTF-8 (BOM or not), else the ``<meta charset>``, else Windows-1252.

    Returns ``(text, warning)``; ``warning`` is set when the encoding had to be guessed.
    """
    try:
        return raw.decode("utf-8-sig"), None
    except UnicodeDecodeError:
        pass
    match = _META_CHARSET_RE.search(raw[:4096])
    if match:
        name = match.group(1).decode("ascii", "replace")
        try:
            return raw.decode(name), None
        except (LookupError, UnicodeDecodeError):
            pass
    # shortcut: cp1252 is the usual encoding of a non-UTF-8 page saved on Windows; anything else is a guess.
    return raw.decode("cp1252", errors="replace"), "page is not UTF-8 and declares no usable charset; read it as Windows-1252"
