"""Keep the reusable library independent of the desktop example."""

from pathlib import Path
import tomllib


def test_library_boundary():
    root = Path(__file__).parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    assert project["name"] == "pyrolyze-gryth"
    assert not project.get("scripts")
    for plugin in ("outline", "inspector"):
        manifest = root / "examples" / plugin / "pyproject.toml"
        spec = tomllib.loads(manifest.read_text())["project"]
        assert spec["entry-points"]["gryth.plugins"][plugin] == f"{plugin}:plugin"
        assert any(dep.startswith("pyrolyze-gryth") for dep in spec["dependencies"])


def test_plugin_import_in_fresh_interpreter():
    import os
    import subprocess
    import sys

    for name in ("outline", "inspector"):
        subprocess.run(
            [sys.executable, "-c", f"from {name} import plugin; assert callable(plugin)"],
            env=dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path)),
            check=True,
        )
