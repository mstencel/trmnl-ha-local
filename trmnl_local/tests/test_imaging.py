import io

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.imaging import HEIGHT, WIDTH, ImageTooLarge, encode_for_device, text_screen


def gradient(w=WIDTH, h=HEIGHT):
    row = np.linspace(0, 255, w, dtype=np.uint8)
    return Image.fromarray(np.tile(row, (h, 1))).convert("RGB")


def noise():
    rng = np.random.default_rng(1)
    return Image.fromarray(rng.integers(0, 256, (HEIGHT, WIDTH), dtype=np.uint8))


def test_output_is_4bit_png_of_device_size():
    png = encode_for_device(gradient())
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert png[24] == 4  # IHDR bit depth
    assert png[25] == 3  # indexed color
    img = Image.open(io.BytesIO(png))
    assert img.size == (WIDTH, HEIGHT)
    assert len(set(img.convert("L").get_flattened_data())) <= 16


def test_palette_is_gray():
    img = Image.open(io.BytesIO(encode_for_device(gradient())))
    pal = img.getpalette()[:48]
    assert all(pal[i] == pal[i + 1] == pal[i + 2] for i in range(0, 48, 3))


def test_resizes_other_sizes():
    img = Image.open(io.BytesIO(encode_for_device(gradient(1000, 700))))
    assert img.size == (WIDTH, HEIGHT)


def test_falls_back_when_too_large():
    # Floyd-Steinberg on a smooth gradient is ~200 KB; the ordered and plain fallbacks are far smaller
    png = encode_for_device(gradient(), max_bytes=50_000)
    assert len(png) <= 50_000
    assert Image.open(io.BytesIO(png)).size == (WIDTH, HEIGHT)


def test_raises_when_nothing_fits():
    with pytest.raises(ImageTooLarge):
        encode_for_device(noise(), max_bytes=1000)


def test_flat_ui_fits_with_first_strategy():
    img = Image.new("RGB", (WIDTH, HEIGHT), "white")
    d = ImageDraw.Draw(img)
    for i in range(6):
        d.rectangle((40 + i * 300, 100, 300 + i * 300, 400), outline="black", width=4)
        d.text((60 + i * 300, 200), "21.5 °C", fill="black")
    assert len(encode_for_device(img)) <= 750_000


def test_text_screen_size():
    assert text_screen("x").size == (WIDTH, HEIGHT)


def test_add_footer_draws_dark_text_at_bottom_only():
    from app.imaging import add_footer
    plain = encode_for_device(Image.new("L", (WIDTH, HEIGHT), 255))
    out = Image.open(io.BytesIO(add_footer(plain, "Sleeping until 06:00"))).convert("L")
    assert out.size == (WIDTH, HEIGHT)
    assert out.crop((0, 0, WIDTH, HEIGHT - 100)).getextrema() == (255, 255)
    assert out.crop((0, HEIGHT - 80, WIDTH, HEIGHT)).getextrema()[0] < 128
