"""Turn screenshots into PNGs a TRMNL can draw: its size, its grays or colors, within its size limit."""

import io
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .screen import DEFAULT, PALETTES, Screen

WIDTH, HEIGHT = DEFAULT.width, DEFAULT.height  # the TRMNL X
MAX_PNG_BYTES = DEFAULT.max_bytes
_BAYER = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) / 16 - 0.5


def _palette_image(colors: list[tuple[int, int, int]]) -> Image.Image:
    img = Image.new("P", (1, 1))
    img.putpalette([v for c in colors for v in c] + [0, 0, 0] * (256 - len(colors)))
    return img


_PALETTE_IMAGES = {name: _palette_image(colors) for name, colors in PALETTES.items()}


def _is_gray(palette: str) -> bool:
    return palette.startswith("gray")


# DejaVu (installed in the add-on image) has glyphs Pillow's built-in font lacks, like "…"
FONT_PATHS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]


def font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in FONT_PATHS:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


# How the screen hangs -> degrees to turn the upright layout (counter-clockwise) into the panel's frame
ORIENTATIONS = {"landscape": 0, "portrait": 90, "landscape_flipped": 180, "portrait_flipped": 270}


def layout_size(orientation: str, screen: Screen = DEFAULT) -> tuple[int, int]:
    """The size of the dashboard as you see it on the wall."""
    w, h = screen.width, screen.height
    return (w, h) if ORIENTATIONS.get(orientation, 0) in (0, 180) else (h, w)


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


def _quantize(img: Image.Image, palette: str, dither: Image.Dither) -> Image.Image:
    return img.convert("RGB").quantize(palette=_PALETTE_IMAGES[palette], dither=dither)


def _ordered(gray: Image.Image, levels: int) -> Image.Image:
    """Ordered (Bayer) dithering to evenly spaced grays: compresses far better than error diffusion."""
    a = np.asarray(gray, dtype=np.float32)
    h, w = a.shape
    threshold = np.tile(_BAYER, (h // 4 + 1, w // 4 + 1))[:h, :w]
    index = np.clip(np.floor(a / 255 * (levels - 1) + 0.5 + threshold), 0, levels - 1)
    img = Image.fromarray(index.astype(np.uint8), "P")
    img.putpalette(_PALETTE_IMAGES[f"gray{levels}"].getpalette())
    return img


def _png(img: Image.Image, colors: int) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", bits=1 if colors <= 2 else 2 if colors <= 4 else 4, optimize=True)
    return buf.getvalue()


def encode_for_device(img: Image.Image, screen: Screen = DEFAULT, max_bytes: int | None = None) -> bytes:
    """An indexed PNG in the screen's exact grays or colors (the firmware only maps each pixel to
    the nearest panel color, so the dithering happens here)."""
    max_bytes = max_bytes or screen.max_bytes
    colors = len(PALETTES[screen.palette])
    source = img.convert("L" if _is_gray(screen.palette) else "RGB")
    if source.size != (screen.width, screen.height):
        source = source.resize((screen.width, screen.height), Image.Resampling.LANCZOS)
    strategies = [lambda: _quantize(source, screen.palette, Image.Dither.FLOYDSTEINBERG)]
    if _is_gray(screen.palette):
        strategies.append(lambda: _ordered(source, colors))
    strategies.append(lambda: _quantize(source, screen.palette, Image.Dither.NONE))
    for strategy in strategies:
        png = _png(strategy(), colors)
        if len(png) <= max_bytes:
            return png
    raise ImageTooLarge(f"no strategy fits {max_bytes} bytes")


def _scaled(size_on_x: int, height: int, minimum: int) -> int:
    """A size tuned on the X (1404 px high), scaled to another screen."""
    return max(minimum, round(size_on_x * height / HEIGHT))


def text_screen(message: str, width: int = WIDTH, height: int = HEIGHT) -> Image.Image:
    img = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(img)
    draw.text((width / 2, height / 2), message, fill=0, font=font(_scaled(48, min(width, height), 24)),
              anchor="mm")
    return img


FOOTER_PX = 72  # on the X
LABEL_PAD = 16


def status_png(message: str, orientation: str = "landscape", screen: Screen = DEFAULT) -> bytes:
    """A device image with one centered message, readable the way the screen hangs."""
    return encode_for_device(orient(text_screen(message, *layout_size(orientation, screen)), orientation),
                             screen)


def annotate(png: bytes, footer: str | None = None, corner: str | None = None,
             orientation: str = "landscape", corner_position: str = "bottom_right",
             screen: Screen = DEFAULT) -> bytes:
    """Draws a footer strip and/or a corner label over an encoded device image, placed as the
    screen hangs. Colors on color screens are kept."""
    mode = "L" if _is_gray(screen.palette) else "RGB"
    white, black = (255, 0) if mode == "L" else ((255, 255, 255), (0, 0, 0))
    img = upright(Image.open(io.BytesIO(png)).convert(mode), orientation)
    width, height = img.size
    short = min(width, height)
    footer_px = _scaled(FOOTER_PX, short, 28)
    pad = _scaled(LABEL_PAD, short, 6)
    draw = ImageDraw.Draw(img)
    if footer:
        draw.rectangle((0, height - footer_px, width, height), fill=white)
        draw.line((0, height - footer_px, width, height - footer_px), fill=black, width=3)
        draw.text((width / 2, height - footer_px / 2), footer, fill=black,
                  font=font(footer_px // 2), anchor="mm")
    if corner:
        f = font(_scaled(28, short, 14))
        left, top, right, low = draw.textbbox((0, 0), corner, font=f)
        box_w, box_h = (right - left) + 2 * pad, (low - top) + 2 * pad
        at_top, at_left = corner_position.startswith("top"), corner_position.endswith("left")
        bottom = height - (footer_px if footer else 0)  # a bottom label sits above the footer
        y0 = 0 if at_top else bottom - box_h
        x0 = 0 if at_left else width - box_w
        draw.rectangle((x0, y0, x0 + box_w, y0 + box_h), fill=white, outline=black, width=2)
        draw.text((x0 + pad, y0 + box_h / 2), corner, fill=black, font=f, anchor="lm")
    return encode_for_device(orient(img, orientation), screen)
