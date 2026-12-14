"""Install the PyRolyze import hook before loading decorated components."""

import pyrolyze  # noqa: F401

from ._plugin import form, outline, plugin, seeds

__all__ = ['form', 'outline', 'plugin', 'seeds']
