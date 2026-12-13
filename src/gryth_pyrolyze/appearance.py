"""Desktop appearance, separate from individual Settings tool lifetimes."""

from dataclasses import dataclass, replace
from functools import lru_cache
from io import BytesIO
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from PIL import Image, ImageDraw, ImageOps


@dataclass(frozen=True)
class Theme:
    label: str
    scheme: str
    canvas: str
    panel: str
    window: str
    text: str
    accent: str


THEMES = {
    "light": Theme(
        "Graphite Light", "light", "#e6e7ea", "#dcdee3", "#f5f6f8", "#2b2e33", "#4f7fe0"
    ),
    "dark": Theme(
        "Graphite Dark", "dark", "#1f2125", "#26282d", "#2c2f34", "#d6d8dd", "#6f9bff"
    ),
    "nord": Theme(
        "Nord", "dark", "#2e3440", "#353c4a", "#3b4252", "#e5e9f0", "#88c0d0"
    ),
    "solar": Theme(
        "Solarized Light",
        "light",
        "#eee8d5",
        "#e4ddc4",
        "#fdf6e3",
        "#586e75",
        "#268bd2",
    ),
}


@dataclass(frozen=True)
class Appearance:
    theme: str = "light"
    zoom: float = 1.0
    font_scale: float = 10.0
    themed: bool = True
    wallpaper: str = ""

    @property
    def palette(self):
        return THEMES[self.theme]

    def change(self, **changes):
        v = replace(self, **changes)
        if (
            v.theme not in THEMES
            or type(v.themed) != bool
            or not isinstance(v.wallpaper, str)
        ):
            raise ValueError("invalid appearance")
        if not 0.7 <= v.zoom <= 1.5 or not 5 <= v.font_scale <= 15:
            raise ValueError("invalid scale")
        return replace(
            v, zoom=round(v.zoom * 20) / 20, font_scale=round(v.font_scale * 2) / 2
        )


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def permitted(url, hosts):
    parts = urlsplit(url)
    return (
        len(url) <= 2048
        and parts.scheme == "https"
        and parts.hostname in hosts
        and parts.port in (None, 443)
        and not parts.username
        and not parts.password
    )


def download(url, hosts):
    if not permitted(url, hosts):
        raise ValueError("image host unavailable")
    with build_opener(NoRedirect()).open(Request(url), timeout=6) as response:
        data = response.read(8_000_001)
    if len(data) > 8_000_000:
        raise ValueError("image too large")
    with Image.open(BytesIO(data), formats=["PNG", "JPEG", "WEBP"]) as src:
        if src.width * src.height > 16000000:
            raise ValueError("too many pixels")
        return ImageOps.exif_transpose(src).convert("RGB")


@lru_cache(maxsize=2)
def landscape(scheme):
    # Original layered hills, independent of the web client's assets.
    import math

    colors = (
        ["#d9e7f5", "#b8cde3", "#94accb", "#728fb3", "#526d98"]
        if scheme == "light"
        else ["#232d44", "#243954", "#1b3049", "#18263b", "#101d31"]
    )
    im = Image.new("RGB", (1500, 720), colors[0])
    draw = ImageDraw.Draw(im)
    draw.ellipse(
        (1070, 76, 1206, 212), fill="#f9e8c5" if scheme == "light" else "#b1c7e4"
    )
    for i, color in enumerate(colors[1:]):
        edge = [
            (x, 290 + i * 96 + 62 * math.sin(x / 153 + i) + 32 * math.sin(x / 77 - i))
            for x in range(0, 1503, 3)
        ]
        draw.polygon([(0, 720), *edge, (1500, 720)], fill=color)
    return im


def swatch(theme, z):
    im = Image.new("RGB", (52, 34), theme.canvas)
    draw = ImageDraw.Draw(im)
    draw.rectangle((6, 6, 33, 25), fill=theme.window)
    draw.text((20, 16), "Aa", anchor="mm", fill=theme.text)
    draw.ellipse((38, 20, 47, 29), fill=theme.accent)
    return im.resize((round(52 * z), round(34 * z)))


def crop(im, w, h, position=0.0):
    wide = round(w * 1.08)
    offset = round((wide - w) * position)
    return ImageOps.fit(im, (wide, h)).crop((offset, 0, offset + w, h))
