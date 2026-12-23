"""An ordinary native plugin with no panel, placement or drag code."""

from importlib import import_module
from gryth import Plugin, Tool


def taps(seed):
    global deliver
    deliver = seed.ui_guard(record)
    return ()


events = []


def record(value):
    import threading

    events.append((threading.get_ident(), value))


def plugin(backend, keys):
    native = import_module(f"plain_{backend}").native

    return Plugin(keys.plugin("test.native"), tools={
        "test.native.custom": Tool("Native", views={backend: native}, tab_taps=taps),
    })


def mounted(widget, tab=None):
    global control, mounted_tab
    mounted_tab = tab
    control = widget
