"""Bounded WebP derivatives for externally hosted listing photos.

The database keeps source photo URLs only. This module downloads images on demand,
creates a resized WebP derivative, and retains only a bounded temporary cache.
Original image files are never written to disk.
"""
from __future__ import annotations

import hashlib
import ipaddress
import os
import socket
import tempfile
import time
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError


CACHE_DIR = Path(os.getenv("COBALT_IMAGE_CACHE_DIR", "/var/lib/cobalt-realty/photo-cache"))
CACHE_MAX_BYTES = max(16 * 1024 * 1024, int(os.getenv("COBALT_IMAGE_CACHE_MAX_BYTES", str(512 * 1024 * 1024))))
CACHE_TTL_SECONDS = max(3600, int(os.getenv("COBALT_IMAGE_CACHE_TTL_SECONDS", str(7 * 24 * 60 * 60))))
MAX_SOURCE_BYTES = 15 * 1024 * 1024
MAX_OUTPUT_BYTES = 3 * 1024 * 1024
MAX_IMAGE_EDGE = 1600
WEBP_QUALITY = 78
TRANSFORM_VERSION = "webp-1600-q78-v1"


class ImageCacheError(ValueError):
    """The source URL or image cannot be safely processed."""


@dataclass(frozen=True)
class CachedImage:
    content: bytes
    cache_hit: bool
    etag: str


def _validate_source_url(url: str) -> str:
    parsed = urlsplit(str(url or "").strip())
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ImageCacheError("Only HTTPS image sources are supported.")
    if parsed.username or parsed.password or parsed.port not in (None, 443):
        raise ImageCacheError("The image source URL is not allowed.")

    hostname = parsed.hostname.rstrip(".")
    if hostname.lower() in {"localhost", "localhost.localdomain"} or hostname.lower().endswith(".localhost"):
        raise ImageCacheError("Private image hosts are not allowed.")

    try:
        addresses = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ImageCacheError("The image host could not be resolved.") from exc
    if not addresses:
        raise ImageCacheError("The image host has no public address.")
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if not ip.is_global:
            raise ImageCacheError("Private or reserved image hosts are not allowed.")
    return parsed.geturl()


def _download_source(url: str) -> bytes:
    current = url
    headers = {
        "User-Agent": "CobaltRealtyPhotoCache/1.0",
        "Accept": "image/avif,image/webp,image/png,image/jpeg,image/*;q=0.8",
    }
    with httpx.Client(timeout=httpx.Timeout(12.0, connect=5.0), follow_redirects=False, trust_env=False) as client:
        for _ in range(4):
            current = _validate_source_url(current)
            try:
                with client.stream("GET", current, headers=headers) as response:
                    if response.status_code in {301, 302, 303, 307, 308}:
                        location = response.headers.get("location")
                        if not location:
                            raise ImageCacheError("The image host returned an invalid redirect.")
                        current = urljoin(current, location)
                        continue
                    response.raise_for_status()
                    content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                    if not content_type.startswith("image/"):
                        raise ImageCacheError("The source did not return an image.")
                    length = response.headers.get("content-length")
                    if length and int(length) > MAX_SOURCE_BYTES:
                        raise ImageCacheError("The source image is too large.")
                    chunks = bytearray()
                    for chunk in response.iter_bytes():
                        chunks.extend(chunk)
                        if len(chunks) > MAX_SOURCE_BYTES:
                            raise ImageCacheError("The source image is too large.")
                    return bytes(chunks)
            except httpx.HTTPError as exc:
                raise ImageCacheError("The source image could not be downloaded.") from exc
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
    for path in CACHE_DIR.glob("*.webp"):
        try:
            if current - path.stat().st_mtime > CACHE_TTL_SECONDS:
                path.unlink(missing_ok=True)
        except OSError:
            continue
    for path in CACHE_DIR.glob("*.tmp"):
        try:
            if current - path.stat().st_mtime > 3600:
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


def _evict_for(required_bytes: int, keep: Path | None = None) -> None:
    if not CACHE_DIR.exists():
        return
    files = []
    total = 0
    for path in CACHE_DIR.glob("*.webp"):
        try:
            stat = path.stat()
        except OSError:
            continue
        total += stat.st_size
        if keep is None or path != keep:
            files.append((stat.st_atime, path, stat.st_size))
    for _, path, size in sorted(files):
        if total + required_bytes <= CACHE_MAX_BYTES:
            break
        try:
            path.unlink(missing_ok=True)
            total -= size
        except OSError:
            continue


def get_optimized_image(url: str) -> CachedImage:
    source_url = _validate_source_url(url)
    CACHE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = _cache_path(source_url)
    now = time.time()
    try:
        stat = target.stat()
        if now - stat.st_mtime <= CACHE_TTL_SECONDS:
            content = target.read_bytes()
            os.utime(target, None)
            return CachedImage(content=content, cache_hit=True, etag=hashlib.sha256(content).hexdigest())
        target.unlink(missing_ok=True)
    except FileNotFoundError:
        pass
    except OSError:
        pass

    optimized = _to_webp(_download_source(source_url))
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
    return CachedImage(content=optimized, cache_hit=False, etag=hashlib.sha256(optimized).hexdigest())


def cache_stats() -> dict:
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
