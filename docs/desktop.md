# Desktop editor

The desktop editor contains the same correction interface as the browser editor.
It runs in its own window with the same project format, revision journal, review
annotations and exports. Qt WebEngine displays the locally served interface;
no images are sent to a remote service.

## Install and launch

From a source checkout, activate a Python environment and run:

```bash
python -m pip install -e ".[desktop]"
cytotoxicvision desktop my-project
```

The optional desktop dependencies are PyQt6 and PyQt6-WebEngine. They are not
needed for browser-only use. Python 3.13 is the recommended starting environment
for the desktop and napari examples. A graphical desktop session is required.

## Launch from Python or Jupyter

```python
import cytotoxicvision as cv

editor = cv.launch_desktop("my-project")
```

The returned value is a Python process handle. The editor opens in a separate
window, without a browser tab or a Qt event loop in the notebook. It uses the
same Python environment as the caller, so install the desktop extra in that
environment. The window opens on the machine running the kernel; a remote
notebook server does not put a window on the laptop accessing it.

Keep the kernel running while editing. Notebook shutdown behavior varies by
platform and kernel; stopping it may terminate child processes. Save and close
the editor through its own window before stopping the kernel. Calling `editor.terminate()` bypasses the
unsaved-change warning and can lose pending edits. To avoid opening duplicate
windows when rerunning a notebook cell:

```python
if "editor" not in globals() or editor.poll() is not None:
    editor = cv.launch_desktop("my-project")
```

Startup and server messages are recorded in `review/desktop.log` inside the
project when launched through Python or napari. Consult this file if the window
does not appear.

## Saving, downloads and closing

**Save changes** writes corrections into the project journal. **Export corrected
masks** writes a complete export into the project. Clicking an export or log
download link opens a native Save dialog for an additional copy.

Closing the window runs the editor's existing unsaved-change check. Cancel the
close request to return to pending edits, then save them. After an accepted
close, the local server stops. Reopen the project to continue from its saved state.

For a browser session, use `cv.launch(project)` or `cytotoxicvision edit project`.
That server runs in the caller's process and must remain running while editing.
