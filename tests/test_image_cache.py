from io import BytesIO

import pytest
from PIL import Image

from app import image_cache


def _jpeg(width=2400, height=1200):
    image = Image.new("RGB", (width, height), (32, 90, 150))
    output = BytesIO()
    image.save(output, format="JPEG", quality=94)
    return output.getvalue()


def test_webp_derivative_is_resized_and_encoded():
    result = image_cache._to_webp(_jpeg())
    with Image.open(BytesIO(result)) as optimized:
        assert optimized.format == "WEBP"
        assert optimized.size == (1600, 800)


def test_cache_persists_only_webp_derivative_and_reuses_it(tmp_path, monkeypatch):
    monkeypatch.setattr(image_cache, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(image_cache, "_resolve_public_host", lambda hostname: ["93.184.216.34"])
    monkeypatch.setattr(image_cache, "_download_source", lambda url: _jpeg())
    url = "https://images.example.test/listing/photo.jpg?token=sample"

    first = image_cache.get_optimized_image(url)
    assert first.cache_hit is False
    assert first.content[:4] == b"RIFF"
    files = list(tmp_path.iterdir())
    assert len(files) == 1
    assert files[0].suffix == ".webp"
    assert files[0].read_bytes() == first.content

    second = image_cache.get_optimized_image(url)
    assert second.cache_hit is True
    assert second.etag == first.etag
    assert len(list(tmp_path.iterdir())) == 1


@pytest.mark.parametrize(
    "url",
    [
        "http://images.example.test/photo.jpg",
        "https://localhost/photo.jpg",
        "https://127.0.0.1/photo.jpg",
        "https://user:pass@images.example.test/photo.jpg",
        "https://images.example.test:8443/photo.jpg",
    ],
)
def test_cache_rejects_non_https_or_private_image_sources(url):
    with pytest.raises(image_cache.ImageCacheError):
        image_cache._validate_source_url(url)


def test_cache_ttl_expires_old_webp_files(tmp_path, monkeypatch):
    monkeypatch.setattr(image_cache, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(image_cache, "CACHE_TTL_SECONDS", 60)
    old = tmp_path / "old.webp"
    old.write_bytes(b"webp")
    import os
    os.utime(old, (1, 1))

    image_cache._purge_expired(now=1000)
    assert not old.exists()
