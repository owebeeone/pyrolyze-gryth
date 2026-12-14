"""Install the PyRolyze import hook before loading decorated components."""

import pyrolyze  # noqa: F401

from ._plugin import form, inspector, plugin

__all__ = ['form', 'inspector', 'plugin']
