"""Toolkit-independent author contracts. Loading a factory is an explicit host decision."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from importlib import metadata
from types import MappingProxyType
from typing import Any

from grip_core import Grip, GripRegistry

ID = re.compile(r"[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)+")
type Params = Mapping[str, Any]


def frozen(mapping):
    return MappingProxyType(dict(mapping))


def payload(params: Params) -> dict:
    if not isinstance(params, Mapping) or any(not isinstance(k, str) for k in params):
        raise ValueError("expected a JSON object")
    encoded = json.dumps(dict(params), allow_nan=False)
    if len(encoded) > 16384:
        raise ValueError("oversized link")
    return json.loads(encoded)


@dataclass(frozen=True)
class ToolLink:
    tool_id: str
    params: Params = field(default_factory=dict)
    version: int = 1


@dataclass(frozen=True)
class LinkField:
    name: str
    grip: Grip
    validate: Callable[[object], bool]
    inherited: bool = False
    required: bool = False


@dataclass(frozen=True)
class Tool:
    label: str
    views: Mapping[str, Callable]
    role: str = "main"
    default_size: tuple[int, int] = (460, 440)
    tab_taps: Callable = lambda seed: ()
    link_fields: tuple[LinkField, ...] = ()
    exports: tuple[Grip, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "views", frozen(self.views))
        object.__setattr__(self, "link_fields", tuple(self.link_fields))
        object.__setattr__(self, "exports", tuple(self.exports))

    def view_for(self, backend):
        """Prefer an explicit override, then the portable view."""
        return self.views.get(backend, self.views.get("*"))

    def validate(self, params, wired=False):
        fields = {f.name: f for f in self.link_fields}
        if set(params) - fields.keys():
            raise ValueError("unknown parameter")
        for name, spec in fields.items():
            if wired and spec.inherited:
                continue
            if name in params:
                if not spec.validate(params[name]):
                    raise ValueError("invalid parameter")
            elif spec.required:
                raise ValueError("missing parameter")


@dataclass(frozen=True)
class Invocation:
    document_id: str | None
    active: int | None
    read_only: bool
    permissions: frozenset[str]
    open: Callable


@dataclass(frozen=True)
class Command:
    label: str
    run: Callable[[Invocation], object]
    hotkey: str | None = None
    enabled: Callable[[Invocation], bool] = lambda state: True
    writes: bool = False
    permission: str | None = None


@dataclass(frozen=True)
class ThemeColor:
    """Plugin-owned RGB defaults indexed by desktop theme ID."""

    label: str
    defaults: Mapping[str, str]
    preview_foregrounds: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self):
        object.__setattr__(self, "defaults", frozen(self.defaults))
        object.__setattr__(self, "preview_foregrounds", frozen(self.preview_foregrounds))


@dataclass(frozen=True)
class Plugin:
    key: Grip
    api_version: int = 2
    tools: Mapping[str, Tool] = field(default_factory=dict)
    commands: Mapping[str, Command] = field(default_factory=dict)
    root_taps: Callable = lambda keys: ()
    theme_colors: Mapping[str, ThemeColor] = field(default_factory=dict)
    # Optional zero-argument status components keyed like Tool.views.
    status_views: Mapping[str, Callable] = field(default_factory=dict)
    # Each row outlet consumes a grip yielding a sequence of native PanelItems.
    navigation: Grip | None = None
    rail: Grip | None = None
    window_mounts: Mapping[object, Callable] = field(default_factory=dict)
    theme_wallpaper: Callable | None = None

    def __post_init__(self):
        object.__setattr__(self, "tools", frozen(self.tools))
        object.__setattr__(self, "commands", frozen(self.commands))
        object.__setattr__(self, "theme_colors", frozen(self.theme_colors))
        object.__setattr__(self, "status_views", frozen(self.status_views))
        object.__setattr__(self, "window_mounts", frozen(self.window_mounts))

    def status_for(self, backend):
        return self.status_views.get(backend, self.status_views.get("*"))


@dataclass(frozen=True, kw_only=True)
class AccessPolicy:
    """Application authority. Publish a new policy whenever access changes."""
    permissions: frozenset[str] = frozenset()
    can_access: Callable[[str], bool] = lambda doc: True
    read_only: bool = False

    def __post_init__(self):
        object.__setattr__(self, "permissions", frozenset(self.permissions))
        if not callable(self.can_access) or type(self.read_only) is not bool:
            raise TypeError("invalid desktop access policy")

    def allows(self, document):
        if not isinstance(document, str) or not document:
            return False
        try:
            return bool(self.can_access(document))
        except Exception:
            return False


class Keys:
    """Intern contracts in the application's own GripRegistry."""

    def __init__(self, registry: GripRegistry):
        self.registry = registry
        for name in (
            "REGISTRY",
            "OPEN_TOOL",
            "OPEN_WIRED",
            "REVEAL",
            "DISPATCH",
            "ACCESS",
            "EFFECTIVE_ACCESS",
            "LOCAL_READ_ONLY",
            "READ_ONLY",
            "DOCUMENT",
            "DOCUMENTS",
            "WORKSPACE_NAME",
            "WINDOWS",
            "EDIT_DOCUMENT",
            "TOOL_ID",
            "PARAMS",
            "SOURCE",
            "PLACEMENT",
            "FOCUSED",
            "STATUS",
            "TITLE",
            "RETARGET",
            "APPEARANCE",
            "THEME",
            "ZOOM",
            "FONT_SCALE",
            "ANIMATIONS",
            "THEMED",
            "WALLPAPER",
            "PALETTE",
            "THEME_COLORS",
            "COLOR_OVERRIDES",
            "RESOLVED_MOTION",
            "IMAGE_STATUS",
            "MCP_STATUS",
            "STATUS_VIEWS",
            "WINDOW_MOUNTS",
            "THEME_WALLPAPER",
            "SET_APPEARANCE",
            "RESET_LAYOUT",
            "SELECTION",
            "SELECT_ITEM",
        ):
            setattr(self, name, self.key(name))

        self.access_keys = frozenset((self.ACCESS, self.EFFECTIVE_ACCESS,
                                      self.READ_ONLY, self.LOCAL_READ_ONLY))

    def key(self, name):
        return self.registry.find_or_add(name, scope="gryth", value_type=object)

    def plugin(self, name: str) -> Grip[Plugin]:
        if not ID.fullmatch(name):
            raise ValueError("plugin ID must be namespaced")
        return self.registry.find_or_add(name, scope="gryth.plugin", value_type=Plugin)


def discover():
    """Return distribution/name/version triples without executing plugin code."""
    return tuple(
        sorted(
            (ep.dist.name, ep.name, ep.dist.version)
            for ep in metadata.entry_points(group="gryth.plugins")
            if ep.dist
        )
    )


def load(identity: tuple[str, str, str], *, allow: set[tuple[str, str, str]]):
    if identity not in allow:
        raise PermissionError("unapproved plugin")
    matches = [
        ep
        for ep in metadata.entry_points(group="gryth.plugins")
        if ep.dist and (ep.dist.name, ep.name, ep.dist.version) == identity
    ]
    if len(matches) != 1:
        raise ValueError("unknown or ambiguous plugin")
    return matches[0].load()
