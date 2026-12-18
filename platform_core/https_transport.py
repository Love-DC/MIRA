"""Direct HTTPS for python-tuf with an independently supplied trust root."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import http.client
import os
from pathlib import Path
import re
import socket
import ssl
from urllib.parse import urlsplit

from tuf.api.exceptions import DownloadError, DownloadHTTPError
from tuf.ngclient import Updater
from tuf.ngclient.fetcher import FetcherInterface

_AUTHORITY = re.compile(r"[a-zA-Z0-9](?:[a-zA-Z0-9.-]*[a-zA-Z0-9])?(?::[0-9]{1,5})?")
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_SEGMENT = re.compile(r"[A-Za-z0-9._-]{1,255}")


class ReleaseSourceUnavailable(DownloadError):
    """The configured source could not be reached (not a trust decision)."""


def _parse(url: str) -> tuple[str, int, str]:
    if (type(url) is not str or not 0 < len(url) <= 2048
            or any(c < "!" or c > "~" for c in url) or any(c in url for c in "?#@%\\")
            or not url.startswith("https://")):
        raise ValueError("HTTPS URL is not canonical")
    parsed = urlsplit(url)
    if not _AUTHORITY.fullmatch(parsed.netloc):
        raise ValueError("invalid HTTPS authority")
    host = parsed.hostname
    port = parsed.port if parsed.port is not None else 443
    if not host or len(host) > 253 or not all(_LABEL.fullmatch(p) for p in host.split(".")) or not 1 <= port <= 65535:
        raise ValueError("invalid HTTPS origin")
    path = parsed.path or "/"
    if path != "/":
        parts = path[1:].removesuffix("/").split("/")
        if not all(_SEGMENT.fullmatch(part) and part not in (".", "..") for part in parts):
            raise ValueError("invalid HTTPS path")
    return host, port, path


class SameOriginHTTPSFetcher(FetcherInterface):
    """Allow only one configured origin and feed; no redirects or proxy URLs."""

    def __init__(self, base_url: str):
        self.host, self.port, path = _parse(base_url)
        self.path = path.rstrip("/") + "/"
        self.prefixes = (self.path + "metadata/", self.path + "targets/")
        origin = "https://" + (self.host if self.port == 443 else f"{self.host}:{self.port}")
        self.base = origin + self.path
        self.metadata_base, self.targets_base = (origin + path for path in self.prefixes)
        self._context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self._context.load_default_certs(ssl.Purpose.SERVER_AUTH)

    def _fetch(self, url: str):
        try:
            host, port, path = _parse(url)
        except ValueError as error:
            raise DownloadError("TUF HTTPS request has an invalid URL") from error
        if ((host, port) != (self.host, self.port) or path.endswith("/") or not path.startswith(self.prefixes)):
            raise DownloadError("TUF HTTPS request outside approved origin/feed")
        return self._read(path)

    def _read(self, path):
        connection = http.client.HTTPSConnection(self.host, self.port, timeout=12, context=self._context)
        try:
            connection.request("GET", path, headers={"Accept-Encoding": "identity"})
            with connection.getresponse() as response:
                if 300 <= response.status < 400:
                    raise DownloadError("TUF HTTPS redirects are disabled")
                if response.status in (502, 503, 504):
                    raise ReleaseSourceUnavailable("TUF HTTPS source temporarily unavailable")
                if response.status != 200:
                    raise DownloadHTTPError(f"TUF HTTPS response {response.status}", response.status)
                if response.getheader("Content-Encoding", "identity").lower() != "identity":
                    raise DownloadError("compressed Content-Encoding is not accepted")
                for chunk in iter(lambda: response.read1(64 * 1024), b""):
                    yield chunk
        except (ConnectionError, TimeoutError, socket.gaierror) as error:
            raise ReleaseSourceUnavailable("TUF HTTPS connection unavailable") from error
        except (OSError, http.client.HTTPException) as error:
            raise DownloadError("TUF HTTPS transport failed") from error
        finally:
            connection.close()


def _private_directory(directory: Path):
    if not directory.is_absolute() or directory.is_symlink() or not directory.is_dir():
        raise ValueError("expected absolute private TUF cache directory")
    if os.name == "posix":
        st = directory.stat()
        if st.st_uid != os.geteuid() or st.st_mode & 0o077:
            raise ValueError("TUF cache must be owned by this process user and private")
    # Windows callers must supply an OS-private directory with matching ACLs.



@contextmanager
def tuf_cache_lock(cache: Path):
    """Coordinate all clients writing metadata to the same private cache."""
    _private_directory(cache)
    lock = cache / ".frontier-desktop.lock"
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as error:
        raise ValueError("目录缓存正在使用；请退出其他实例后重试。") from error
    try:
        os.close(fd)
        yield
    finally:
        lock.unlink()


def build_https_updater(*, base_url: str, bootstrap: bytes, cache_dir: Path) -> Updater:
    """Caller owns a private cache with serialized writers and the trusted root."""
    if type(bootstrap) is not bytes or not 0 < len(bootstrap) <= 512 * 1024:
        raise ValueError("an independently trusted TUF root is required")
    fetcher = SameOriginHTTPSFetcher(base_url)
    cache = Path(cache_dir)
    _private_directory(cache)
    identity = hashlib.sha256(fetcher.base.encode("ascii") + b"\0" + bootstrap).hexdigest()
    bucket = cache / identity
    bucket.mkdir(mode=0o700, exist_ok=True)
    _private_directory(bucket)
    return Updater(str(bucket), fetcher.metadata_base, target_base_url=fetcher.targets_base,
                   fetcher=fetcher, bootstrap=bootstrap)
