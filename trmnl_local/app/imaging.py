"""Turn screenshots into PNGs the TRMNL X can draw: 1872x1404, 16 grays, <= 750 KB."""

import io
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1872, 1404
MAX_PNG_BYTES = 750_000  # firmware MAX_IMAGE_SIZE on PSRAM boards (include/config.h)
GRAY_LEVELS = 16

_GRAYS = [round(i * 255 / (GRAY_LEVELS - 1)) for i in range(GRAY_LEVELS)]
_PALETTE_IMAGE = Image.new("P", (1, 1))
_PALETTE_IMAGE.putpalette([v for g in _GRAYS for v in (g, g, g)] + [0, 0, 0] * (256 - GRAY_LEVELS))
_BAYER = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) / 16 - 0.5


# DejaVu (installed in the add-on image) has glyphs Pillow's built-in font lacks, like "…"
FONT_PATHS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]


def font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in FONT_PATHS:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


# How the screen hangs -> degrees to turn the upright layout (counter-clockwise) into the panel's frame
ORIENTATIONS = {"landscape": 0, "portrait": 90, "landscape_flipped": 180, "portrait_flipped": 270}


def layout_size(orientation: str) -> tuple[int, int]:
    """The size of the dashboard as you see it on the wall."""
    return (WIDTH, HEIGHT) if ORIENTATIONS.get(orientation, 0) in (0, 180) else (HEIGHT, WIDTH)


def orient(img: Image.Image, orientation: str) -> Image.Image:
    """Turns an upright layout into the panel's landscape frame."""
    angle = ORIENTATIONS.get(orientation, 0)
    return img.rotate(angle, expand=True) if angle else img


def upright(img: Image.Image, orientation: str) -> Image.Image:
    """Turns a panel-frame image back the way it hangs on the wall."""
    angle = ORIENTATIONS.get(orientation, 0)
    return img.rotate(-angle, expand=True) if angle else img


class ImageTooLarge(Exception):
    pass


def _quantize(gray: Image.Image, dither: Image.Dither) -> Image.Image:
    return gray.convert("RGB").quantize(palette=_PALETTE_IMAGE, dither=dither)


def _ordered(gray: Image.Image) -> Image.Image:
    a = np.asarray(gray, dtype=np.float32)
    h, w = a.shape
    threshold = np.tile(_BAYER, (h // 4 + 1, w // 4 + 1))[:h, :w]
    levels = np.clip(np.floor(a / 255 * (GRAY_LEVELS - 1) + 0.5 + threshold), 0, GRAY_LEVELS - 1)
    img = Image.fromarray(levels.astype(np.uint8), "P")
    img.putpalette(_PALETTE_IMAGE.getpalette())
    return img


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", bits=4, optimize=True)
    return buf.getvalue()


def encode_for_device(img: Image.Image, width: int = WIDTH, height: int = HEIGHT,
                      max_bytes: int = MAX_PNG_BYTES) -> bytes:
    gray = img.convert("L")
    if gray.size != (width, height):
        gray = gray.resize((width, height), Image.Resampling.LANCZOS)
    strategies = (
        lambda: _quantize(gray, Image.Dither.FLOYDSTEINBERG),
        lambda: _ordered(gray),
        lambda: _quantize(gray, Image.Dither.NONE),
    )
    for strategy in strategies:
        png = _png(strategy())
        if len(png) <= max_bytes:
            return png
    raise ImageTooLarge(f"no strategy fits {max_bytes} bytes")


def text_screen(message: str, width: int = WIDTH, height: int = HEIGHT) -> Image.Image:
    img = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(img)
    draw.text((width / 2, height / 2), message, fill=0, font=font(48), anchor="mm")
    return img


FOOTER_PX = 72
LABEL_PAD = 16


def status_png(message: str, orientation: str = "landscape") -> bytes:
    """A device image with one centered message, readable the way the screen hangs."""
    return encode_for_device(orient(text_screen(message, *layout_size(orientation)), orientation))


def annotate(png: bytes, footer: str | None = None, corner: str | None = None,
             orientation: str = "landscape", corner_position: str = "bottom_right") -> bytes:
    """Draws a footer strip and/or a bottom-right corner label over an encoded device image,
    along the bottom of the screen as it hangs."""
    img = upright(Image.open(io.BytesIO(png)).convert("L"), orientation)
    width, height = img.size
    draw = ImageDraw.Draw(img)
    if footer:
        draw.rectangle((0, height - FOOTER_PX, width, height), fill=255)
        draw.line((0, height - FOOTER_PX, width, height - FOOTER_PX), fill=0, width=3)
        draw.text((width / 2, height - FOOTER_PX / 2), footer, fill=0, font=font(36), anchor="mm")
    if corner:
        f = font(28)
        left, top, right, low = draw.textbbox((0, 0), corner, font=f)
        box_w, box_h = (right - left) + 2 * LABEL_PAD, (low - top) + 2 * LABEL_PAD
        at_top, at_left = corner_position.startswith("top"), corner_position.endswith("left")
        bottom = height - (FOOTER_PX if footer else 0)  # a bottom label sits above the footer
        y0 = 0 if at_top else bottom - box_h
        x0 = 0 if at_left else width - box_w
        draw.rectangle((x0, y0, x0 + box_w, y0 + box_h), fill=255, outline=0, width=2)
        draw.text((x0 + LABEL_PAD, y0 + box_h / 2), corner, fill=0, font=f, anchor="lm")
    return encode_for_device(orient(img, orientation))
