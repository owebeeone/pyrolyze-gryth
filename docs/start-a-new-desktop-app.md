# Start a new desktop app

Give this page to your coding assistant along with one sentence describing
what a user should be able to do. For example, “Select a note, edit its title
and see the new title in the list.” Build that workflow in a new app repository.

## 1. Install from PyPI

Copy the [starter](../examples/starter/) into an empty app repository,
including its hidden `.github` folder. Start with Python 3.12 or newer. These commands use
PowerShell on Windows. On macOS or Linux, use `.venv/bin/python` instead of
`.venv\Scripts\python.exe`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe app.py
```

[Gryth with Qt](https://pypi.org/project/pyrolyze-gryth/0.1.5/) brings in GRIP,
PyRolyze and the Qt backend. Declare direct dependencies in `pyproject.toml`.
Keep the app runnable using published packages alone.

## 2. Build one working tool

1. Choose **Next steps** in Notes. Check that the preview changes and the
   window closes cleanly. See [desktop lifecycle](applications.md#run-a-minimal-desktop).
2. Replace Notes with a [tool](plugins.md) for your workflow. Register its factory with
   the desktop and open it by its tool link. Keep domain logic in the app.
3. Test that an edit updates every affected view without a manual refresh.

**Required rule for all app components — use GRIP only.** Do not use
`use_state`, `use_effect` or `use_memo`, even for local UI state. Reuse
Gryth's GRIP session and the tool's context. Define grips for the values the
UI needs, store changing values in atoms and derive dependent values through
taps. Subscribe in components with `use_grip`. For example, store the selected
note ID once and derive the selected note's title from that ID and the notes.
See the [GRIP quickstart](https://github.com/owebeeone/pyrolyze/blob/main/docs/user/GRIP_Quickstart.md).

**Enforce this rule in CI.** Keep the [starter test](../examples/starter/test_hooks.py) that parses all application Python
files with `ast`. Reject imports and uses of the three hooks above, including
aliases and qualified calls. Ignore comments and strings. Start with an empty
approval list. Each exception needs explicit project-owner approval, a unique
ID, file, hook and reason, plus a matching ID on the exact source line.
Fail on missing, mismatched, reused or stale approvals. Never exempt a whole
file. See the [GRIP React demo's source check](https://github.com/owebeeone/grip-react-demo/blob/main/scripts/no-react-state.test.mjs)
for the approval pattern.

**Optional storage.** For versioned data, install
`gyldan==0.1.0rc1` with the same environment's Python and follow the
[Gyldan quickstart](https://pypi.org/project/gyldan/0.1.0rc1/#quick-start).
Create a fresh app-owned database. Automate a test that commits an edit,
closes the database and reads the saved value after reopening. When upgrading
to RC2, rerun that test on a copy of RC1 data before updating the lock file.

## 3. Use the workspace as an optional reference

For local documentation, install [GWZ](https://owebeeone.github.io/gwz-cli/QuickStart/)
and run this from the parent directory of the app.

```sh
gwz clone https://github.com/owebeeone/grip-pyrolyze-wz.git
```

Read Gryth's [application guide](applications.md) and [Outline example](../examples/outline/).
The checkout can be ahead of PyPI. Keep it off the app's import path and
check APIs against the installed versions. Use [Gadren](https://github.com/owebeeone/gadren)
only to see how a desktop comes together. Leave its code and catalog separate.

## 4. Send framework fixes upstream

Log and surface API failures. Reproduce the problem in a clean PyPI environment
and check for an existing fix. If one exists, link it and identify the release
needed. Otherwise, prepare a focused pull request in the repository that owns
the defect. Include the smallest reproducer, OS and package versions, expected
and actual behavior, a regression test and the fix. Send the maintainer the
PR link. Keep framework workarounds out of the app.

**Done when** a colleague can clone just the app, install its locked dependencies
from PyPI, launch it with one documented command and pass the workflow test.
Commit the tested lock file and document how to run the test.
