import asyncio
from pathlib import Path

import pytest
import pyvips
from fastapi import HTTPException

from storitch import config
from storitch.routes import download_convert_routes as routes


@pytest.mark.parametrize(
    ('arguments', 'cache_key', 'expected'),
    [
        ('SX320_SY80', 'SX320', {'width': 320}),
        ('SY80_SX320', 'SX320', {'width': 320}),
        ('sy80sx320', 'SX320', {'width': 320}),
        ('SY80', 'SY80', {'height': 80}),
    ],
)
def test_resize_precedence(
    arguments: str, cache_key: str, expected: dict[str, int]
) -> None:
    args: dict[str, int] = {}
    assert routes._get_size(arguments, args) == cache_key
    assert args == expected


def test_only_selected_resize_is_validated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(config, 'allowed_resizes', [320])
    args: dict[str, int] = {}
    assert routes._get_size('SY80_SX320', args) == 'SX320'
    assert args == {'width': 320}
    with pytest.raises(HTTPException) as exc:
        routes._get_size('SY320_SX80', {})
    assert exc.value.status_code == 400


def test_conversion_publishes_only_completed_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = tmp_path / 'image'
    original.write_bytes(b'original')
    cache = tmp_path / 'image@SX320.webp'

    def convert(path: str, output: str, args: dict[str, int]) -> str:
        Path(output).write_bytes(b'complete-image')
        assert not cache.exists()
        return output

    monkeypatch.setattr(routes, 'vips_convert', convert)
    result = asyncio.run(routes.convert(cache))
    assert result == cache
    assert cache.read_bytes() == b'complete-image'
    assert set(tmp_path.iterdir()) == {original, cache}


def test_failed_conversion_discards_partial_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = tmp_path / 'image'
    original.write_bytes(b'original')
    cache = tmp_path / 'image@SX320.webp'

    def convert(path: str, output: str, args: dict[str, int]) -> str:
        Path(output).write_bytes(b'partial-image')
        raise pyvips.Error('conversion failed')

    monkeypatch.setattr(config, 'allow_imagemagick_fallback', False)
    monkeypatch.setattr(routes, 'vips_convert', convert)
    assert asyncio.run(routes.convert(cache)) is None
    assert list(tmp_path.iterdir()) == [original]
