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


def test_annotate_footer_draws_dark_text_at_bottom_only():
    from app.imaging import annotate
    plain = encode_for_device(Image.new("L", (WIDTH, HEIGHT), 255))
    out = Image.open(io.BytesIO(annotate(plain, footer="Sleeping until 06:00"))).convert("L")
    assert out.size == (WIDTH, HEIGHT)
    assert out.crop((0, 0, WIDTH, HEIGHT - 100)).getextrema() == (255, 255)
    assert out.crop((0, HEIGHT - 80, WIDTH, HEIGHT)).getextrema()[0] < 128


def test_annotate_corner_label_bottom_right_only():
    from app.imaging import annotate
    plain = encode_for_device(Image.new("L", (WIDTH, HEIGHT), 255))
    out = Image.open(io.BytesIO(annotate(plain, corner="Updated 14:32"))).convert("L")
    assert out.crop((WIDTH - 400, HEIGHT - 80, WIDTH, HEIGHT)).getextrema()[0] < 128
    assert out.crop((0, 0, WIDTH, HEIGHT - 120)).getextrema() == (255, 255)
    assert out.crop((0, HEIGHT - 120, 800, HEIGHT)).getextrema() == (255, 255)


def test_font_falls_back_when_no_font_file(monkeypatch):
    from app import imaging
    monkeypatch.setattr(imaging, "FONT_PATHS", ["/nonexistent/font.ttf"])
    assert imaging.font(40) is not None


def test_font_uses_first_existing_file(monkeypatch, tmp_path):
    from app import imaging
    candidates = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                  "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial Unicode.ttf"]
    real = next((c for c in candidates if __import__("os").path.exists(c)), None)
    if real is None:
        pytest.skip("no TrueType font on this machine")
    monkeypatch.setattr(imaging, "FONT_PATHS", ["/nonexistent/font.ttf", real])
    assert imaging.font(40).path == real



# --- orientation ---------------------------------------------------------------------------

def marked_layout(size):
    img = Image.new("L", size, 255)
    ImageDraw.Draw(img).rectangle((0, 0, 99, 99), fill=0)   # black marker at the layout's top-left
    return img


def test_layout_size():
    from app.imaging import layout_size
    assert layout_size("landscape") == layout_size("landscape_flipped") == (WIDTH, HEIGHT)
    assert layout_size("portrait") == layout_size("portrait_flipped") == (HEIGHT, WIDTH)


def test_orient_turns_the_layout_into_the_device_frame():
    from app.imaging import layout_size, orient
    cases = {"landscape": (10, 10), "landscape_flipped": (WIDTH - 10, HEIGHT - 10),
             "portrait": (10, HEIGHT - 10), "portrait_flipped": (WIDTH - 10, 10)}
    for orientation, marker in cases.items():
        out = orient(marked_layout(layout_size(orientation)), orientation)
        assert out.size == (WIDTH, HEIGHT), orientation
        assert out.getpixel(marker) == 0, orientation


def test_upright_undoes_orient():
    from app.imaging import layout_size, orient, upright
    for orientation in ("landscape", "portrait", "landscape_flipped", "portrait_flipped"):
        layout = marked_layout(layout_size(orientation))
        back = upright(orient(layout, orientation), orientation)
        assert back.size == layout.size and back.getpixel((10, 10)) == 0, orientation


def test_annotate_footer_follows_the_orientation():
    from app.imaging import annotate
    plain = encode_for_device(Image.new("L", (WIDTH, HEIGHT), 255))
    out = Image.open(io.BytesIO(annotate(plain, footer="Sleeping", orientation="portrait"))).convert("L")
    # the portrait layout's bottom edge is the device image's right edge
    assert out.crop((WIDTH - 60, 0, WIDTH, HEIGHT)).getextrema()[0] < 128
    assert out.crop((0, HEIGHT - 60, WIDTH - 100, HEIGHT)).getextrema() == (255, 255)


def test_text_screen_in_portrait_is_device_sized():
    from app.imaging import status_png
    png = status_png("Waiting", "portrait")
    assert Image.open(io.BytesIO(png)).size == (WIDTH, HEIGHT)



def test_corner_label_positions():
    from app.imaging import annotate
    plain = encode_for_device(Image.new("L", (WIDTH, HEIGHT), 255))
    boxes = {"bottom_right": (WIDTH - 400, HEIGHT - 80, WIDTH, HEIGHT),
             "bottom_left": (0, HEIGHT - 80, 400, HEIGHT),
             "top_right": (WIDTH - 400, 0, WIDTH, 80),
             "top_left": (0, 0, 400, 80)}
    for position, box in boxes.items():
        out = Image.open(io.BytesIO(annotate(plain, corner="Updated 14:32",
                                             corner_position=position))).convert("L")
        assert out.crop(box).getextrema()[0] < 128, position
        others = [b for p, b in boxes.items() if p != position]
        assert all(out.crop(b).getextrema() == (255, 255) for b in others), position


def test_corner_label_sits_above_the_footer():
    from app.imaging import FOOTER_PX, annotate
    plain = encode_for_device(Image.new("L", (WIDTH, HEIGHT), 255))
    out = Image.open(io.BytesIO(annotate(plain, footer="Battery 9 %", corner="Updated 14:32",
                                         corner_position="bottom_left"))).convert("L")
    assert out.crop((0, HEIGHT - FOOTER_PX - 70, 400, HEIGHT - FOOTER_PX - 5)).getextrema()[0] < 128


def test_corner_label_top_left_in_portrait_is_top_left_on_the_wall():
    from app.imaging import annotate, upright
    plain = encode_for_device(Image.new("L", (WIDTH, HEIGHT), 255))
    out = Image.open(io.BytesIO(annotate(plain, corner="Updated 14:32", corner_position="top_left",
                                         orientation="portrait"))).convert("L")
    wall = upright(out, "portrait")                       # 1404 x 1872, as it hangs
    assert wall.crop((0, 0, 400, 80)).getextrema()[0] < 128


# --- other screens: OG grays, BWRY and Spectra 6 colors --------------------------------------

from app.screen import PALETTES, PRESETS, Screen

OG, BWRY = PRESETS["og"], PRESETS["bwry"]
FRAME = Screen(1600, 1200, "spectra6", 5_500_000)


def colors_of(png):
    return {c for _, c in Image.open(io.BytesIO(png)).convert("RGB").getcolors(1 << 24)}


def blocks(size):
    img = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, 99, 99), fill=(255, 0, 0))
    d.rectangle((100, 0, 199, 99), fill=(255, 255, 0))
    d.rectangle((200, 0, 299, 99), fill=(0, 0, 255))
    d.text((20, 200), "21.5 °C", fill="black")
    return img


def test_og_gets_a_2bit_png_with_4_grays():
    png = encode_for_device(gradient(800, 480), OG)
    assert (png[24], png[25]) == (2, 3)
    assert Image.open(io.BytesIO(png)).size == (800, 480)
    assert colors_of(png) <= set(PALETTES["gray4"])


def test_two_grays_give_a_1bit_png():
    png = encode_for_device(gradient(800, 480), Screen(800, 480, "gray2", 90_000))
    assert png[24] == 1 and colors_of(png) <= set(PALETTES["gray2"])


def test_og_dashboard_fits_its_size_limit():
    img = Image.new("RGB", (800, 480), "white")
    d = ImageDraw.Draw(img)
    for i in range(3):
        d.rectangle((20 + i * 260, 40, 250 + i * 260, 200), outline="black", width=3)
        d.text((40 + i * 260, 100), "21.5 °C", fill="black")
    assert len(encode_for_device(img, OG)) <= 90_000


def test_bwry_keeps_red_and_yellow():
    png = encode_for_device(blocks((800, 480)), BWRY)
    out = Image.open(io.BytesIO(png)).convert("RGB")
    assert png[24] == 2 and colors_of(png) <= set(PALETTES["bwry"])
    assert out.getpixel((50, 50)) == (255, 0, 0)
    assert out.getpixel((150, 50)) == (255, 255, 0)


def test_spectra6_keeps_blue():
    png = encode_for_device(blocks((1600, 1200)), FRAME)
    out = Image.open(io.BytesIO(png)).convert("RGB")
    assert png[24] == 4 and colors_of(png) <= set(PALETTES["spectra6"])
    assert out.getpixel((250, 50)) == (0, 0, 255)


def test_annotate_keeps_colors():
    from app.imaging import annotate
    png = annotate(encode_for_device(blocks((800, 480)), BWRY), footer="Battery 9 %", screen=BWRY)
    out = Image.open(io.BytesIO(png)).convert("RGB")
    assert out.getpixel((50, 50)) == (255, 0, 0) and out.size == (800, 480)


def test_status_and_layout_follow_the_screen():
    from app.imaging import layout_size, status_png
    assert Image.open(io.BytesIO(status_png("Waiting", "landscape", OG))).size == (800, 480)
    assert layout_size("portrait", OG) == (480, 800)
