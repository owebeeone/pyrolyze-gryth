"""Desktop appearance, separate from individual Settings tool lifetimes."""

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, fields, replace
from functools import lru_cache
from io import BytesIO
from time import monotonic
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from gryth import ID, ThemeColor, frozen
from PIL import Image, ImageDraw, ImageOps
from pyrolyze.motion import BackgroundMotion, ButtonMotion, LayoutMotion, Mode, MotionPolicy


@dataclass(frozen=True)
class Theme:
    label: str
    scheme: str
    canvas: str
    panel: str
    window: str
    text: str
    accent: str
    on_accent: str = "#111827"

    border: str = "#414956"
    muted: str = "#adb5c3"
    selection: str | None = None
    link: str = "#89b6ff"
    faint: str = "#8591a2"
    ok: str = "#57cf99"
    warn: str = "#efb35b"
    error: str = "#ff808b"
    number: str = "#c3ccff"
    flash: str = "#493f24"

    def tab_colors(self):
        def blend(base, tint):
            return "#" + "".join(
                f"{round(a * 0.7 + b * 0.3):02x}"
                for a, b in zip(bytes.fromhex(base[1:]), bytes.fromhex(tint[1:]))
            )

        return {
            "canvas": self.canvas,
            "idle": self.window,
            "hover": blend(self.window, self.accent),
            "text": self.text,
            "grip": blend(self.text, self.window),
            "selected": self.accent,
            "selected_text": self.on_accent,
            "selected_grip": blend(self.on_accent, self.accent),
            "underline": blend(self.accent, self.on_accent),
        }


THEMES = {
    "light": Theme(
        "Graphite Light", "light", "#e6e7ea", "#dcdee3", "#f5f6f8", "#2b2e33", "#4f7fe0",
        border="#b8bec9", muted="#566174", faint="#747e8c", link="#1f63c4",
        ok="#19794a", warn="#a8650a", error="#c22f3d", number="#3847a8", flash="#fbf0c9",
    ),
    "dark": Theme(
        "Graphite Dark", "dark", "#1f2125", "#26282d", "#2c2f34", "#d6d8dd", "#6f9bff"
    ),
    "gyldan": Theme(
        "Gyldan Dark", "dark", "#0e1116", "#1c232e", "#151a22", "#dde3ee", "#e2b04a",
        "#1a1405", border="#262f3d", muted="#8b96aa", selection="#243347", link="#6cb6ff",
        faint="#5b667a", ok="#4cc38a", warn="#e5a13a", error="#f0616d",
        number="#b6c2ff", flash="#3a3214",
    ),
    "solar": Theme(
        "Solarized Light",
        "light",
        "#eee8d5",
        "#e4ddc4",
        "#fdf6e3",
        "#586e75",
        "#268bd2",
        border="#c4beac", muted="#586e75", faint="#76898a", link="#176a9c",
        ok="#39754d", warn="#926500", error="#b82c2b", number="#5856a0", flash="#f6e6ae",
    ),
}


ANIMATIONS = {
    "system": MotionPolicy(layout=LayoutMotion(duration_ms=280), button=ButtonMotion(140), background=BackgroundMotion(280)),
    "off": MotionPolicy(mode=Mode.INSTANT),
    **{
        speed: MotionPolicy(
            layout=LayoutMotion(duration_ms=duration),
            button=ButtonMotion(feedback),
            background=BackgroundMotion(duration),
            follow_system=False,
        )
        for speed, duration, feedback in (("fast", 120, 70), ("medium", 280, 140), ("slow", 850, 400))
    },
}


def valid_color(value):
    return isinstance(value, str) and bool(re.fullmatch(r"#[0-9a-fA-F]{6}", value))


def validate_colors(plugin):
    for name, spec in plugin.theme_colors.items():
        if not (isinstance(name, str) and ID.fullmatch(name)
                and name.startswith(plugin.key.name + ".")
                and isinstance(spec, ThemeColor) and isinstance(spec.label, str)
                and spec.label.strip() and spec.defaults.keys() == THEMES.keys()
                and all(valid_color(value) for value in spec.defaults.values())
                and spec.preview_foregrounds.keys() <= THEMES.keys()
                and all(valid_color(value) for value in spec.preview_foregrounds.values())):
            raise ValueError(f"Invalid theme color {name!r}")


def resolve_colors(registry, theme, overrides):
    values = {name: spec.defaults[theme] for plugin in registry.values()
              for name, spec in plugin.theme_colors.items()}
    for key, name, value in overrides:
        if key == theme and name in values:
            values[name] = value
    return frozen(values)


def normalize_overrides(rows):
    colors = {}
    if not isinstance(rows, (list, tuple)):
        raise ValueError("Invalid theme overrides")
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) != 3:
            raise ValueError("Invalid theme override")
        theme, name, value = row
        if not (isinstance(theme, str) and theme in THEMES and isinstance(name, str)
                and ID.fullmatch(name) and valid_color(value)):
            raise ValueError("Invalid theme override")
        colors[theme, name] = value.lower()
    return tuple((key, name, value) for (key, name), value in sorted(colors.items()))


@dataclass(frozen=True)
class Appearance:
    theme: str = "light"
    zoom: float = 1.0
    font_scale: float = 10.0
    themed: bool = True
    wallpaper: str = ""
    animations: str = "system"
    color_overrides: tuple[tuple[str, str, str], ...] = ()

    def effective_speed(self, reduced: bool) -> str:
        if self.animations == "system":
            return "off" if reduced else "medium"
        return self.animations

    def resolved_motion(self, reduced: bool) -> MotionPolicy:
        return ANIMATIONS["off"] if self.effective_speed(reduced) == "off" else self.motion

    @property
    def motion(self) -> MotionPolicy:
        return ANIMATIONS[self.animations]

    @property
    def palette(self):
        return THEMES[self.theme]

    def change(self, **changes):
        if "color_overrides" in changes:
            changes["color_overrides"] = normalize_overrides(changes["color_overrides"])
        v = replace(self, **changes)
        if (
            v.theme not in THEMES
            or v.animations not in ANIMATIONS
            or type(v.themed) != bool
            or not isinstance(v.wallpaper, str)
        ):
            raise ValueError("invalid appearance")
        if not 0.7 <= v.zoom <= 1.5 or not 5 <= v.font_scale <= 15:
            raise ValueError("invalid scale")
        return replace(
            v, zoom=round(v.zoom * 20) / 20, font_scale=round(v.font_scale * 2) / 2
        )


class _ApplicationAppearance:
    """Borrow the resolved application atom. Its registration outlives the desk."""

    persisted_by_desk = False

    def __init__(self, context, grip):
        self.context = context
        self.grip = grip

    def _provider(self):
        # Follow GRIP's choice if the application replaces its provider.
        node = self.context.get_context_node().get_resolved_providers().get(self.grip)
        if node is None:
            raise RuntimeError("application appearance provider was removed")
        return node.get_producers()[self.grip].tap

    def get(self):
        return self._provider().get()

    def set(self, value):
        self._provider().set(value)

    def set_default_theme(self, theme):
        raise RuntimeError("the application owns the theme")

    def snapshot(self):
        return {}

    def prepare_restore(self, data):
        return lambda: None

    def reset(self):
        pass


class _LocalAppearance:
    """Synchronous snapshot for persistence and native adapters. Only atoms store values."""

    persisted_by_desk = True

    def __init__(self, atoms, default):
        self.default = default
        self.atoms = atoms

    def get(self):
        return Appearance(**{name: tap.get() for name, tap in self.atoms.items()})

    def set(self, value):
        for name, tap in self.atoms.items():
            if tap.get() != getattr(value, name):
                tap.set(getattr(value, name))

    def set_default_theme(self, theme):
        self.default = self.default.change(theme=theme)
        self.set(self.get().change(theme=theme))

    def snapshot(self):
        return {"appearance": asdict(self.get())}

    def prepare_restore(self, data):
        # Validate before replacing the board. Apply only after the tabs restore.
        saved = dict(data.get("appearance", {}))
        if data["version"] == 1 and saved.get("animations") == "medium":
            saved["animations"] = "system"
        if saved.get("theme") == "nord":
            saved["theme"] = "gyldan"
        if saved.get("theme") not in THEMES:
            saved["theme"] = self.default.theme
        value = self.default.change(**saved)
        return lambda: self.set(value)

    def reset(self):
        self.set(self.default)


def install_appearance(desk, root, derive):
    """Choose storage once, before registering any desk appearance producers."""
    k = desk.keys
    grips = {field.name: getattr(k, field.name.upper()) for field in fields(Appearance)}
    # query establishes the provider link. A default drip value alone does
    # not tell us whether an application tap is already registered.
    desk.grok.query(k.APPEARANCE, desk.main)
    if k.APPEARANCE in desk.main.get_context_node().get_resolved_providers():
        preferences = _ApplicationAppearance(desk.main, k.APPEARANCE)
        for name, grip in grips.items():
            derive(grip, [k.APPEARANCE], lambda value, name=name: getattr(value, name))
    else:
        default = Appearance()
        preferences = _LocalAppearance({
            name: root(grip, getattr(default, name)) for name, grip in grips.items()
        }, default)
        derive(k.APPEARANCE, list(grips.values()),
               lambda *values: Appearance(**dict(zip(grips, values))))
    derive(k.THEME_COLORS, [k.REGISTRY, k.THEME, k.COLOR_OVERRIDES], resolve_colors)
    derive(k.PALETTE, [k.THEME], lambda theme: THEMES[theme])
    derive(k.RESOLVED_MOTION, [k.ANIMATIONS, desk.reduced_key],
           lambda speed, reduced: Appearance(animations=speed).resolved_motion(reduced))
    return preferences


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


class Wallpaper:
    """Fit one image to the desk. Native layers reveal it in window coordinates."""

    def __init__(self):
        self.layers = {}
        self.source = self.fitted = None
        self.revision = 0

    def attach(self, widget, layer, region=None):
        self.layers[widget] = (layer, region)
        layer.last_box = None

    def detach(self, widget):
        entry = self.layers.pop(widget, None)
        if entry:
            entry[0].clear()

    def refresh(self, source, regions):
        empty = {r.id for r in regions if not r.tabs}
        if source is not self.source:
            self.source = source
            self.fitted = None
        for layer, region in self.layers.values():
            if source is None or (region is not None and region not in empty):
                if layer.last_box is not None:
                    layer.clear()
                    layer.last_box = None
                continue
            bounds = layer.bounds()
            if not bounds:
                continue
            size, box = bounds
            if self.fitted is None or self.fitted.size != size:
                self.fitted = ImageOps.fit(source, size, method=Image.Resampling.BILINEAR)
                self.revision += 1
            if (self.revision, box) != layer.last_box:
                layer.draw(self.fitted.crop(box))
                layer.last_box = (self.revision, box)


class WallpaperDownloads:
    """Optional per-desk downloader. Only poll() publishes results on the UI thread."""

    def __init__(self, desk, image_hosts):
        if desk.downloads is not None or desk.host is not None or desk.stopping:
            raise RuntimeError("install one wallpaper service before mount")
        self.desk = desk
        self.image_hosts = frozenset(image_hosts)
        self.future = self.image = self.url = None
        self.due = 0
        self.closed = False
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="wallpaper")
        desk.downloads = self
        desk.services.callback(self.close)

    def close(self):
        if not self.closed:
            self.closed = True
            self.pool.shutdown(wait=False, cancel_futures=True)
            self.future = self.image = None

    def poll(self, url):
        if self.closed:
            return False
        changed = False
        if self.url != url:
            self.url = url
            self.image = None
            changed = True
            if self.future:
                self.future.cancel()
            self.future = None
            self.due = monotonic() + 0.5 if url else 0
            self.desk.image_status.set("Loading wallpaper…" if url else "")
        if self.due and monotonic() >= self.due:
            self.due = 0
            self.future = self.pool.submit(download, url, self.image_hosts)
        if self.future and self.future.done():
            try:
                self.image = self.future.result()
                self.desk.image_status.set("")
            except Exception:
                self.desk.image_status.set(
                    "Wallpaper unavailable. Check the URL and approved hosts."
                )
            changed = True
            self.future = None
        return changed
