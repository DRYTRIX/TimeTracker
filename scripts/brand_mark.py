"""Draw the TimeTracker mark (a T made of time blocks) with Pillow.

Same geometry as app/static/images/timetracker-logo.svg, for the places that
cannot render an SVG, such as the mobile build in CI.
"""

from PIL import Image, ImageDraw

TILE = "#1B4D89"
BLOCK = "#ffffff"
RUNNING = "#F97316"

_VIEWBOX = 512
_TILE_RADIUS = 116
_BLOCK_RADIUS = 22
# x, y, width, height, colour
_BLOCKS = (
    (96, 104, 96, 88, BLOCK),
    (208, 104, 96, 88, BLOCK),
    (320, 104, 96, 88, BLOCK),
    (208, 208, 96, 88, BLOCK),
    (208, 312, 96, 96, RUNNING),
)
_OVERSAMPLE = 4


def draw_mark(size: int, tile: str = "rounded", scale: float = 1.0) -> Image.Image:
    """Return the mark as an RGBA image.

    tile: "rounded" (transparent corners), "square" (full bleed) or "none".
    scale: size of the T relative to the logo, about the centre.
    """
    unit = size * _OVERSAMPLE / _VIEWBOX
    canvas = size * _OVERSAMPLE
    image = Image.new("RGBA", (canvas, canvas), TILE if tile == "square" else (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    if tile == "rounded":
        draw.rounded_rectangle([0, 0, canvas - 1, canvas - 1], radius=_TILE_RADIUS * unit, fill=TILE)

    centre = _VIEWBOX / 2
    for x, y, width, height, colour in _BLOCKS:
        left = (centre + (x - centre) * scale) * unit
        top = (centre + (y - centre) * scale) * unit
        box = [left, top, left + width * scale * unit - 1, top + height * scale * unit - 1]
        draw.rounded_rectangle(box, radius=_BLOCK_RADIUS * scale * unit, fill=colour)
    return image.resize((size, size), Image.LANCZOS)
