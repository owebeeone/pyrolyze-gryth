import asyncio
import os
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from app import Desktop, open_notes
from notes import NOTES


class DesktopTest(unittest.TestCase):
    def test_selection_changes_preview(self):
        desk = Desktop(backend="qt6")
        self.addCleanup(lambda: asyncio.run(desk.shutdown()))
        open_notes(desk)
        root = desk.mount()
        self.addCleanup(root.close)
        self.addCleanup(desk.host.close)
        advance = desk.host.tick
        observed = []

        def tick():
            advance()
            for view in tuple(desk.host.views.values()):
                if "Next steps" not in view.controls:
                    continue
                text = view.controls["preview"].text()
                if not observed:
                    observed.append(text)
                    view.controls["Next steps"].click()
                elif text != observed[-1]:
                    observed.append(text)
                    desk.stop()
                break

        desk.host.tick = tick
        desk.host.module.run(root, desk.host, 5)
        self.assertFalse(desk.errors)
        self.assertEqual(observed, [NOTES["Ideas"], NOTES["Next steps"]])
