# Using a Gryth desktop

A **desk** is the workspace inside your application. Each **tool** opens in a tab. A **pane** holds a group of tabs, with one visible at a time. You can move a tab to another pane or give it its own window.

Start your application as usual. Its menu determines which tools you can open. For example, Gyldan uses the **Gyldan** menu. The sample desk also has a developer sidebar. Your application may omit that sidebar or use different tool names.

## Try a linked pair of views

If you have the separate Grip Py Demo application with its Gryth examples installed, run `gryth qt6 --example --memory`. Substitute `tk` or, on macOS, `appkit` for an installed alternative. This temporary desk lets you experiment without replacing a saved layout. Installing the Gryth library alone provides no launcher.

1. Select **Outline**, choose **Sources**, then choose **Inspect this view**. Inspector shows the current selection.
2. Select **Decisions** in Outline. Inspector follows along. Enter a note in Outline.
3. Choose **Gryth → New outline**. Both outlines show the same document note. Each keeps its own selection.
4. Under **Follow a view** in Inspector, choose the second Outline. Change its selection, then choose **Pin selection**. Changing Outline again now leaves Inspector on the pinned section. Choose a source again to resume following.

## Arrange your workspace

| Goal | Action |
|---|---|
| Switch tabs | Select a tab or use Control+Tab and Control+Shift+Tab, including on macOS. With the tab strip focused, use Left and Right. |
| Compare views | Drag a tab to a pane edge and release on the split target. In the demo you can also use **Split**. Drag the divider to resize. |
| Combine panes | Drop a tab onto the other pane's centre. **Unsplit / Join**, where available, combines neighbouring panes and keeps their tabs. |
| Float a tool | Drag its tab outside the main window and release. Drag the ordinary window title to move it around. |
| Dock it again | Drag **Drag to dock** from the title bar or strip below it. Drop on a tab strip or the centre of a pane to join it. Drop at an edge to split. Escape cancels. On Windows the floating window can disappear temporarily during the drag so you can see the target. |
| Close one view | Use the tab's ×, Control+W on Windows or Linux, or Command+W on macOS. Closing a floating window closes its tab. Dock it first if you want to keep it. |

If the × is hidden on a narrow tab, use the shortcut or **Close tab** in the demo sidebar. Opening a tool again can create another copy. Choose an existing view in **Windows** to select its tab or bring its floating window forward. The window stays where you put it. Choose **Dock** to return it to its home pane.

## Change the display

Open **Settings**. All Settings tabs on the same desk control the same appearance. Changes apply as you make them.

- **Scale** adjusts the interface from 70% to 150%. **Font scale** adjusts text separately.
- **Theme** offers Graphite Light, Graphite Dark, Gyldan Dark and Solarized Light. Compare a floating tool alongside the main window. Native window decorations may follow platform accessibility settings.
- **Animations** shows the effective speed in the heading. **System** means Off when the operating system requests reduced motion and Medium otherwise. Over Remote Desktop, try **Slow** and reorder tabs. Fast, Medium and Slow override the system preference for this desk. Choose **Off** to stop animations or **System** to follow the computer again.
- **Wallpaper** can use the theme's image. A custom HTTPS address takes priority. Clear the address and enable **Use the theme’s wallpaper** to restore the default. The application decides which image hosts are allowed.

## Restore or troubleshoot

Read the note under **Desk** before choosing **Reset layout**. A locally saved desk can reset both its layout and display defaults. Applications storing appearance separately keep those preferences. Temporary desks cannot reset a saved layout. Saving a layout does not guarantee your application has saved document edits.

| Symptom | What to check |
|---|---|
| A command is disabled | Select the relevant document or tab. Editing can require write access or application permissions. |
| A restored tab says **Missing tool** | Ask the application maintainer to enable the matching plugin. Choose **Retry** once it is available. |
| A wallpaper is unavailable | Clear the custom address or check the approved HTTPS host with the application maintainer. |
| Settings reports a storage error | Keep a copy of important work. Ask the maintainer to check the desk file before relying on restoration. |
