"""Bounded file cache for optimized derivatives of externally hosted photos.

The PostgreSQL record keeps only the provider's source URL. Original image bytes
are never persisted. Only resized WebP derivatives are kept under CACHE_DIR.
"""
from __future__ import annotations

import hashlib
import http.client
import ipaddress
import os
import socket
import ssl
import tempfile
import threading
import time
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from PIL import Image, ImageOps, UnidentifiedImageError


CACHE_DIR = Path(os.getenv("COBALT_IMAGE_CACHE_DIR", "/var/lib/cobalt-realty/photo-cache"))
CACHE_MAX_BYTES = max(16 * 1024 * 1024, int(os.getenv("COBALT_IMAGE_CACHE_MAX_BYTES", str(512 * 1024 * 1024))))
CACHE_TTL_SECONDS = max(3600, int(os.getenv("COBALT_IMAGE_CACHE_TTL_SECONDS", str(7 * 24 * 60 * 60))))
MAX_SOURCE_BYTES = 15 * 1024 * 1024
MAX_OUTPUT_BYTES = 3 * 1024 * 1024
MAX_IMAGE_EDGE = 1600
WEBP_QUALITY = 78
TRANSFORM_VERSION = "webp-1600-q78-v2"
_CACHE_LOCK = threading.RLock()


class ImageCacheError(ValueError):
    """The source URL or image cannot be safely processed."""


@dataclass(frozen=True)
class CachedImage:
    content: bytes
    cache_hit: bool
    etag: str


def _resolve_public_host(hostname: str) -> list[str]:
    try:
        results = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ImageCacheError("The image host could not be resolved.") from exc
    addresses = []
    for result in results:
        address = result[4][0]
        ip = ipaddress.ip_address(address)
        if not ip.is_global:
            raise ImageCacheError("Private or reserved image hosts are not allowed.")
        if address not in addresses:
            addresses.append(address)
    if not addresses:
        raise ImageCacheError("The image host has no public address.")
    return addresses


def _validate_source_url(url: str) -> tuple[str, str, int, str]:
    value = str(url or "").strip()
    if not value or len(value) > 4096:
        raise ImageCacheError("The image source URL is invalid.")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise ImageCacheError("The image source URL is invalid.") from exc
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ImageCacheError("Only HTTPS image sources are supported.")
    if parsed.username or parsed.password or port not in (None, 443):
        raise ImageCacheError("The image source URL is not allowed.")

    hostname = parsed.hostname.rstrip(".").lower()
    if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith(".localhost"):
        raise ImageCacheError("Private image hosts are not allowed.")
    _resolve_public_host(hostname)
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    return parsed.geturl(), hostname, 443, path


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connect to a previously validated public IP while preserving TLS SNI."""

    def __init__(self, hostname: str, port: int, address: str):
        super().__init__(hostname, port, timeout=8, context=ssl.create_default_context())
        self._validated_address = address

    def connect(self) -> None:
        raw = socket.create_connection((self._validated_address, self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


def _download_one(url: str) -> tuple[int, str, str | None, bytes | None]:
    normalized, hostname, port, path = _validate_source_url(url)
    addresses = _resolve_public_host(hostname)
    last_error = None
    for address in addresses:
        connection = _PinnedHTTPSConnection(hostname, port, address)
        try:
            connection.request(
                "GET",
                path,
                headers={
                    "Host": hostname,
                    "User-Agent": "CobaltRealtyPhotoCache/1.0",
                    "Accept": "image/avif,image/webp,image/png,image/jpeg,image/*;q=0.8",
                    "Connection": "close",
                },
            )
            response = connection.getresponse()
            status = response.status
            location = response.getheader("Location")
            content_type = response.getheader("Content-Type", "").split(";", 1)[0].strip().lower()
            length = response.getheader("Content-Length")
            if status in {301, 302, 303, 307, 308}:
                response.read(1024)
                return status, content_type, location, None
            if status < 200 or status >= 300:
                raise ImageCacheError(f"The image host returned HTTP {status}.")
            if not content_type.startswith("image/"):
                raise ImageCacheError("The source did not return an image.")
            if length:
                try:
                    if int(length) > MAX_SOURCE_BYTES:
                        raise ImageCacheError("The source image is too large.")
                except ValueError:
                    raise ImageCacheError("The source returned an invalid content length.")
            chunks = bytearray()
            while True:
                chunk = response.read(min(64 * 1024, MAX_SOURCE_BYTES + 1 - len(chunks)))
                if not chunk:
                    break
                chunks.extend(chunk)
                if len(chunks) > MAX_SOURCE_BYTES:
                    raise ImageCacheError("The source image is too large.")
            return status, content_type, None, bytes(chunks)
        except ImageCacheError:
            raise
        except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
            last_error = exc
        finally:
            connection.close()
    raise ImageCacheError("The source image could not be downloaded.") from last_error


def _download_source(url: str) -> bytes:
    current = url
    for _ in range(4):
        status, _, location, content = _download_one(current)
        if status in {301, 302, 303, 307, 308}:
            if not location:
                raise ImageCacheError("The image host returned an invalid redirect.")
            current = urljoin(current, location)
            continue
        if content is None:
            raise ImageCacheError("The source image returned an empty response.")
        return content
    raise ImageCacheError("Too many redirects while fetching the image.")


def _to_webp(source: bytes) -> bytes:
    try:
        with Image.open(BytesIO(source)) as opened:
            width, height = opened.size
            if width <= 0 or height <= 0 or width * height > 40_000_000:
                raise ImageCacheError("The image dimensions are not allowed.")
            image = ImageOps.exif_transpose(opened)
            image.thumbnail((MAX_IMAGE_EDGE, MAX_IMAGE_EDGE), Image.Resampling.LANCZOS)
            if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
                converted = image.convert("RGBA")
            else:
                converted = image.convert("RGB")
            output = BytesIO()
            converted.save(output, format="WEBP", quality=WEBP_QUALITY, method=5)
            data = output.getvalue()
            if not data or len(data) > MAX_OUTPUT_BYTES:
                raise ImageCacheError("The optimized image exceeds the cache item limit.")
            return data
    except ImageCacheError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ImageCacheError("The source image format is not supported.") from exc


def _cache_path(url: str) -> Path:
    key = hashlib.sha256((TRANSFORM_VERSION + "\\n" + url).encode("utf-8")).hexdigest()
    return CACHE_DIR / (key + ".webp")


def _purge_expired(now: float | None = None) -> None:
    if not CACHE_DIR.exists():
        return
    current = time.time() if now is None else now
    for pattern, age_limit in (("*.webp", CACHE_TTL_SECONDS), ("*.tmp", 3600)):
        for path in CACHE_DIR.glob(pattern):
            try:
                if current - path.stat().st_mtime > age_limit:
                    path.unlink(missing_ok=True)
            except OSError:
                continue


def _cache_size() -> int:
    total = 0
    if CACHE_DIR.exists():
        for path in CACHE_DIR.glob("*.webp"):
            try:
                total += path.stat().st_size
            except OSError:
                continue
    return total


def _evict_for(required_bytes: int) -> None:
    files = []
    total = 0
    for path in CACHE_DIR.glob("*.webp"):
        try:
            stat = path.stat()
        except OSError:
            continue
        total += stat.st_size
        files.append((stat.st_atime, path, stat.st_size))
    for _, path, size in sorted(files):
        if total + required_bytes <= CACHE_MAX_BYTES:
            break
        try:
            path.unlink(missing_ok=True)
            total -= size
        except OSError:
            continue


def _etag(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def get_optimized_image(url: str) -> CachedImage:
    with _CACHE_LOCK:
        normalized, _, _, _ = _validate_source_url(url)
        CACHE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        target = _cache_path(normalized)
        now = time.time()
        try:
            stat = target.stat()
            if now - stat.st_mtime <= CACHE_TTL_SECONDS:
                content = target.read_bytes()
                os.utime(target, None)
                return CachedImage(content=content, cache_hit=True, etag=_etag(content))
            target.unlink(missing_ok=True)
        except FileNotFoundError:
            pass
        except OSError:
            pass

        # Only the resized derivative is written. The original exists in memory only.
        optimized = _to_webp(_download_source(normalized))
        if len(optimized) <= CACHE_MAX_BYTES:
            _purge_expired(now)
            _evict_for(len(optimized))
            fd, tmp_name = tempfile.mkstemp(prefix="image-", suffix=".tmp", dir=str(CACHE_DIR))
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(optimized)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.chmod(tmp_name, 0o600)
                os.replace(tmp_name, target)
            finally:
                try:
                    os.unlink(tmp_name)
                except FileNotFoundError:
                    pass
        return CachedImage(content=optimized, cache_hit=False, etag=_etag(optimized))


def cache_stats() -> dict:
    with _CACHE_LOCK:
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
            _purge_expired()
            files = list(CACHE_DIR.glob("*.webp"))
            size = _cache_size()
        except OSError:
            files = []
            size = 0
        return {
            "files": len(files),
            "bytes": size,
            "max_bytes": CACHE_MAX_BYTES,
            "ttl_seconds": CACHE_TTL_SECONDS,
            "directory": str(CACHE_DIR),
        }
