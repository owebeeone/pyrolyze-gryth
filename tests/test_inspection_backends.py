"""Exercise optional inspection providers without importing a toolkit into Gryth."""
from importlib.util import find_spec
import subprocess
import sys

import pytest


@pytest.mark.parametrize("backend", ["tk", "appkit"])
def test_inspection(backend):
    if not find_spec("pyrolyze_" + backend) or (backend == "appkit" and sys.platform != "darwin"):
        pytest.skip("backend unavailable")
    subprocess.run([sys.executable, "-c", PROGRAM, backend], check=True, timeout=25)


PROGRAM = """
from importlib import import_module
from dataclasses import replace
import sys
import pyrolyze

tk = sys.argv[1] == 'tk'
m = import_module('pyrolyze_' + sys.argv[1] + '.extensions.inspection')
if tk:
    host = m.tk.Tk()
    host.geometry('320x240')
    host.update()
else:
    m.A.NSApplication.sharedApplication()
    host = m.A.NSView.alloc().initWithFrame_(((0, 0), (320, 240)))
events = []
class Renderer:
    def render(self, state, width, height):
        events.append(state)
        return bytes((255, 0, 0, 255)) * (width * height), (width, height)
    def pick(self, x, y):
        return x, y
    def close(self):
        events.append('closed')

binding = m.SurfaceBinding()
def send(*args):
    events.append(args)
action = m.Action("Reset", lambda *args: send('reset', *args))
spec = m.ImageView('image', 42, Renderer, send, (action,), (0,0,True), send,
                   None, '#111111', 'Title', '', 'test.png', cursor_zoom=True)
binding.update(spec)
binding.attach(host)
if tk:
    host.update()
v = binding.widget
v.paint()
assert 42 in events and v.photo is not None
v.wheel(1, 220, 60)
assert events[-1] == ('wheel', (1, .25, .25)), events
v.down(2, 220, 60)
v.move(244, 84)
assert events[-1] == ('zoom', (1, .25, .25))
v.up(2, 244, 84)
binding.update(replace(spec, cursor_zoom=False))
v.wheel(-1, 20, 60)
assert events[-1] == ('wheel', -1)
v.down(1, 20, 60)
v.up(1, 20, 60)
assert events[-1] == ('select', (20, 60))
binding.detach(host)
assert events[-1] == 'closed'
rows = (m.Row('all', None, 'Headers', 'headers', None, False),
        m.Row('j', 'all', 'J1', 'connector', True, True))
binding.update(m.Outline('parts', ('Part','Visible'), ('Assembly','Ontology'), 1, send,
                         action, rows, send, send, (action,), (action,)))
binding.attach(host)
if tk:
    host.update()
v = binding.widget
if tk:
    v.tree.event_generate("<<TreeviewSelect>>")
else:
    v.controls[-2].performClick_(None)
    assert events[-1] == ('connector',)
v.choose('j')
v.toggle('all')
assert events[-2:] == [('connector',), ('headers', True)]
binding.detach(host)
if tk:
    host.destroy()
"""
