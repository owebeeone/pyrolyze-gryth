# Gryth starter

Copy this whole directory into an empty repository, including `.github`.
Use Python 3.12 on Windows. From the copied directory run in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe app.py
```

On macOS or Linux use `.venv/bin/python` for the last three commands.
Choose **Next steps** to change the preview. Each tab owns its selection.
The data is in memory. No database or workspace checkout is required.

- `app.py` owns the desktop and shutdown sequence.
- `notes.py` registers the tool. An atom holds the selection and a function
  tap derives the preview. The component subscribes to its tab with
  `use_grip`. The panel reads the tab's grips through `tab.read`.
- `test_app.py` clicks the actual Qt control offscreen and checks the preview.
- `test_hooks.py` scans Python sources for prohibited hooks. Keep the approval
  list empty unless the project owner authorizes a specific exception.
- The included GitHub Actions workflow runs when the copied folder becomes
  the repository root.

Replace the sample data and tool with your first workflow. Follow
[Start a new desktop app](https://github.com/owebeeone/pyrolyze-gryth/blob/main/docs/start-a-new-desktop-app.md)
for state management, optional persistence and upstream fixes.
