# Segmentation correction in napari

CytotoxicVision registers a napari plugin named **Segmentation correction**.
The plugin launches the full correction editor in a separate desktop window.
It uses the same editing tools, save history and exports as the browser editor.

## Install

Use the environment in which napari is installed. From the CytotoxicVision checkout:

```bash
python -m pip install -e ".[napari]"
napari
```

The extra installs napari with PyQt6 and the desktop renderer. If napari already
uses another Qt backend, install `.[desktop]` in that environment instead. The
editor runs in a separate process and uses PyQt6 there; it does not change the
Qt backend of the running napari application.

## Open a project

1. Create a project using the CLI or `cv.create_project`, as shown in the README.
2. Open **Plugins → CytotoxicVision → Segmentation correction**.
3. Select `project.json` inside the project directory.
4. Click **Run**. The editor opens in its own window.

Repeated clicks reuse the running editor for that project. After it closes, the
same command opens it again. Save changes and close through the editor window.
Closing napari leaves the separate editor process running.

The optional viewing companion, `cv.open_napari(project)`, displays original
images and read-only snapshots of saved masks. Reopen it to refresh after saving.
Native napari label editing and live synchronization are not included in 1.0.0.

## Python implementation

The plugin consists of three parts:

| Part | Location | Role |
| --- | --- | --- |
| Launcher function | `src/cytotoxicvision/napari_plugin.py` | Validates the project selection and starts or reuses its desktop process |
| Plugin manifest | `src/cytotoxicvision/napari.yaml` | Registers the command and generated file-selection widget |
| Package entry point | `pyproject.toml`, `napari.manifest` | Lets napari discover the installed plugin |

The desktop process uses `cv.launch` internally and embeds the existing
interface in a Qt WebEngine window. Corrections therefore use the existing
revision journal. The plugin does not write mask files through a second save path.
The [napari plugin tutorial](https://napari.org/stable/plugins/building_a_plugin/first_plugin.html)
describes the manifest and entry-point format.

Validate an installed package with:

```bash
npe2 validate --imports cytotoxicvision
```

Plugin discovery must also be checked after installing the built wheel. An
editable installation alone does not show that the manifest was included in
the distribution. Fiji integration remains deferred.
