# A napari plugin for segmentation correction

CytotoxicVision already has a Python package and a napari viewing companion.
`cv.open_napari(project)` opens the original images and read-only snapshots of
saved masks. It does not register a plugin in napari's Plugins menu.

The next step is a small Python panel that opens the existing browser editor
from napari. This keeps correction tools, review history and conflict handling
in the same implementation. The recipe below is a proposed extension; these
plugin files and entry points are not installed by the current package.

## 1. Add a launcher command

Create `src/cytotoxicvision/napari_plugin.py`:

```python
from pathlib import Path
import webbrowser

from . import launch

_sessions = {}


def launch_editor(project_file: Path):
    """Open a CytotoxicVision project in the correction editor."""
    project_file = Path(project_file).expanduser().resolve()
    if project_file.name != "project.json" or not project_file.is_file():
        raise ValueError("Select a CytotoxicVision project.json file")

    # Reuse an open session so repeated clicks keep the same editor address.
    session = _sessions.get(project_file)
    if session is None or session.closed:
        session = launch(project_file.parent, open_browser=False)
        _sessions[project_file] = session
    webbrowser.open(session.url)
```

The `Path` parameter gives napari's generated widget a file selector. Users
select `project.json` in a project created through the CLI or Python API.
The existing launcher validates the project and stops its server when Python
exits. Keep napari running while editing and save changes before closing it.

## 2. Describe the widget in a manifest

Create `src/cytotoxicvision/napari.yaml`:

```yaml
name: cytotoxicvision
display_name: CytotoxicVision
contributions:
  commands:
    - id: cytotoxicvision.launch_editor
      title: Open segmentation correction
      python_name: cytotoxicvision.napari_plugin:launch_editor
  widgets:
    - command: cytotoxicvision.launch_editor
      display_name: Segmentation correction
      autogenerate: true
```

Add the manifest entry point to `pyproject.toml`:

```toml
[project.entry-points."napari.manifest"]
cytotoxicvision = "cytotoxicvision:napari.yaml"
```

Extend the existing package-data table to include the manifest:

```toml
[tool.setuptools.package-data]
cytotoxicvision = ["viewer/*.js", "viewer/*.css", "viewer/*.html", "napari.yaml"]
```

Add `classifiers = ["Framework :: napari"]` under `[project]` for plugin
discovery. Keep the browser editor's base installation independent of Qt.
Users can install the plugin into an existing napari environment, or use the
current `napari` extra to create a local environment with Qt.

The [napari plugin tutorial](https://napari.org/stable/plugins/building_a_plugin/first_plugin.html)
documents manifests, entry points and generated widgets.

## 3. Install and validate the plugin

After adding the files and metadata, run from the repository:

```bash
python -m pip install -e ".[napari]"
npe2 validate --imports src/cytotoxicvision/napari.yaml
napari
```

Open **Plugins → CytotoxicVision → Segmentation correction**, select a project's
`project.json`, and run the command. Confirm that the browser opens the correct
project, repeated clicks reuse its address, and exiting napari's Python process
ends the server. Closing only a viewer window in Jupyter leaves its kernel running.
Test an invalid project path as well as import, save, reopen and export. Build a
wheel and repeat plugin discovery after installing it into a fresh environment;
an editable install alone does not establish that the manifest was packaged.

## Later: native editing in napari

A launcher panel does not add native napari mask editing or live synchronization.
Those features need an explicit save operation that writes through CytotoxicVision's
revision journal. Before enabling editable label layers, test frame/layer mapping,
integer label IDs, review metadata, concurrent edits and recovery after failure.
Directly overwriting the imported mask TIFF would lose the current save semantics.

Jupyter access remains available through `cv.launch(project)`. Use `%gui qt`
before calling `cv.open_napari(project)` in a local notebook when a native viewing
window is useful. Fiji integration remains deferred.
