"""One versioned local record, written atomically on the UI thread."""

import json
import os
import tempfile
from dataclasses import asdict
from pathlib import Path

from pyrolyze.magic_tabs import Applied, PaneGroup

from gryth import ToolLink

from .appearance import Appearance
from .geometry import WindowPlacement


def encode(layout):
    if isinstance(layout, str):
        return layout
    return {
        "vertical": layout.vertical,
        "weights": layout.weights,
        "children": [encode(c) for c in layout.children],
    }


def decode(layout, regions):
    if isinstance(layout, str) and layout and layout not in regions:
        regions.append(layout)
        return layout
    if not isinstance(layout, dict):
        raise ValueError("invalid region")
    weights = layout["weights"]
    if weights and not all(type(w) == int and w > 0 for w in weights):
        raise ValueError("invalid weights")
    return PaneGroup(
        tuple(decode(c, regions) for c in layout["children"]),
        bool(layout["vertical"]),
        tuple(weights) if weights else None,
    )


class SessionState:
    def snapshot(self):
        a = self.workbench.snapshot

        def record(id, region, floating=False):
            tab = self.sessions[id]
            src = self.sessions.get(tab.source)
            return dict(
                key=tab.key,
                tool=tab.tool_id,
                params=dict(tab.params),
                region=region,
                source=src.key if src else None,
                floating=floating,
            )

        tabs = [record(t.id, r.id) for r in a.regions for t in r.tabs]
        tabs.extend(record(f.tab.id, f.home, True) for f in a.floating)
        active = self.sessions.get(a.active)
        result = dict(
            version=2,
            tabs=tabs,
            layout=encode(a.docking_layout),
            width=self.sidebar_width,
            active=active.key if active else None,
            document=self.document_id,
            selected=[self.sessions[r.selected].key for r in a.regions if r.selected],
        )
        if self.store:
            result.update(self.window_state())
        if not self.external:
            result["appearance"] = asdict(self.appearance.get())
        return result

    def window_state(self):
        """Return the main window's last normal size and placement as JSON data."""
        if not self.window_size:
            return {}
        result = {"window_size": self.window_size}
        placement = self.window_placement.get()
        if placement and self.window_size == (placement.bounds.width, placement.bounds.height):
            result["window_placement"] = asdict(placement)
        return result

    def restore_window_state(self, data):
        """Track the main window and reopen it as saved. Call before mounting.

        Use this when the application stores the window but not the whole session.
        Invalid data is ignored.
        """
        self.track_window = True
        size = data.get("window_size") if isinstance(data, dict) else None
        if (isinstance(size, (list, tuple)) and len(size) == 2
                and all(type(value) is int and value > 0 for value in size)):
            self.window_size = tuple(size)
            if self.backend == "qt6":
                placement = WindowPlacement.from_dict(data.get("window_placement"))
                if placement and self.window_size == (placement.bounds.width, placement.bounds.height):
                    self.window_placement.set(placement)

    def restore(self, data):
        if self.sessions or data["version"] not in (1, 2) or len(data["tabs"]) > 256:
            raise ValueError("requires empty desk and supported snapshot")
        regions = []
        layout = decode(data["layout"], regions)
        if "main" not in regions:
            raise ValueError("missing default regions")
        entries = {}
        for row in data["tabs"]:
            key = row["key"]
            if (
                not isinstance(key, str)
                or not key
                or key in entries
                or (row["region"] not in regions and row["region"] not in self.lazy_panes)
                or type(row["floating"]) is not bool
                or (row["source"] is not None and not isinstance(row["source"], str))
            ):
                raise ValueError("invalid or duplicate tab identity")
            link = self.checked(
                ToolLink(row["tool"], row["params"]),
                restore=True,
                wired=bool(row["source"]),
            )
            entries[key] = (link, row)
        for key in entries:
            seen = set()
            while key in entries:
                if key in seen:
                    raise ValueError("cyclic record")
                seen.add(key)
                key = entries[key][1]["source"]
        if any(key not in entries for key in data["selected"]) or (
            data["active"] is not None and data["active"] not in entries
        ):
            raise ValueError("invalid selection")
        doc = data.get("document")
        if doc is not None and (
            not isinstance(doc, str) or not doc or not self.access.can_access(doc)
        ):
            raise ValueError("inaccessible document")
        width = max(150, min(420, int(data["width"])))
        appearance = self.appearance.get()
        if not self.external:
            saved = dict(data.get("appearance", {}))
            # Version 1 wrote Medium even when the user never chose a speed.
            if data["version"] == 1 and saved.get("animations") == "medium":
                saved["animations"] = "system"
            from .appearance import THEMES

            if saved.get("theme") == "nord":
                saved["theme"] = "gyldan"
            if saved.get("theme") not in THEMES:
                saved["theme"] = "light"
            appearance = Appearance().change(**saved)
        if self.host:
            raise ValueError("restore before mounting")
        previous = self.workbench
        board = type(previous)(self, tuple(regions), layout)
        ids = {}
        try:
            for key, (link, row) in entries.items():
                opened = board.open((link, key), region=row["region"])
                if not isinstance(opened, Applied):
                    raise ValueError("cannot restore binding")
                ids[key] = opened.tab_id
            for key, (_, row) in entries.items():
                if row["source"] in ids:
                    self.wire(ids[key], ids[row["source"]])
            for key in [*data["selected"], data["active"]]:
                if key in ids:
                    board.select(ids[key])
            board.finish_restore()
            self.document(data.get("document"))
        except Exception:
            board.dispose()
            raise
        self._layout_started = True
        self.workbench = board
        self.board_atom.set(board)
        previous.dispose()
        self.pending_floats = [ids[k] for k, (_, r) in entries.items() if r["floating"]]
        self.sidebar_width = width
        if self.store:
            self.restore_window_state(data)
        if not self.external:
            self.appearance.set(appearance)

    @property
    def store(self):
        return self.persistence.path if self.persistence else None

    def load(self):
        return bool(self.persistence and self.persistence.load())

    def save(self):
        return bool(self.persistence and self.persistence.save())

    def reset(self):
        if not self.persistence or not self.persistence.clear():
            return False
        self.pending_floats.clear()
        self.resetting = True
        if self.host:
            self.host.save_after = None
        for tab in tuple(self.sessions.values()):
            tab.retire()
        self.workbench.dispose()
        self.finish_reset()
        return True

    def finish_reset(self):
        # A new workbench starts numbering at one. Wait for every old
        # presentation (including any outstanding floating holds) to release.
        if not self.resetting or self.sessions or self.failed or self.stopping:
            return
        self.window_size = None
        self.window_placement.set(None)
        self.sidebar_width = 200
        self.debug = self.collapsed = False
        self.workbench = self.new_board()
        if not self.external:
            self.appearance.set(self.default_appearance)
        self.resetting = False
        self.safe("setup", "desktop", self.setup, self)
        self.board_atom.set(self.workbench)
        self.changed()


class SessionStore:
    """Optional file storage. Applications retain their snapshot and restore hooks."""

    def __init__(self, desk, path):
        if desk.persistence is not None or desk.host is not None or desk.stopping:
            raise RuntimeError("install one session store before mount")
        self.path = Path(path)
        self.desk = desk
        desk.persistence = self
        desk.stack.callback(self.close)

    def close(self):
        self.path = None

    def load(self):
        if self.path is None or not self.path.exists():
            return False
        try:
            if self.path.stat().st_size > 4_000_000:
                raise ValueError("oversized snapshot")
            self.desk.restore(json.loads(self.path.read_text(encoding="utf8")))
            return True
        except Exception:
            self.desk.error("restore", "desktop")
            self.path = None
            return False

    def save(self):
        if not self.path or self.desk.stopping or self.desk.resetting or self.desk.read_only:
            return False
        try:
            if self.desk.host and self.desk.backend == "qt6":
                self.desk.host.capture_window()
            self.path.parent.mkdir(exist_ok=True, parents=True)
            with tempfile.NamedTemporaryFile(
                dir=self.path.parent, mode="w", encoding="utf8", delete=False
            ) as out:
                tmp = out.name
                json.dump(self.desk.snapshot(), out, allow_nan=False)
            os.replace(tmp, self.path)
            return True
        except Exception:
            self.desk.error("save", "desktop")
            return False
        finally:
            if "tmp" in locals():
                Path(tmp).unlink(missing_ok=True)

    def clear(self):
        if not self.path or self.desk.read_only or self.desk.stopping:
            return False
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            self.desk.error("reset", "desktop")
            return False
        return True
