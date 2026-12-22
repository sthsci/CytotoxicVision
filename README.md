<img align="right" width="112" height="112" alt="CytotoxicVision logo: peach and blue cell outlines" src="https://raw.githubusercontent.com/sthsci/CytotoxicVision/main/src/cytotoxicvision/icon.png">

# CytotoxicVision

CytotoxicVision is a local editor for microscopy images and segmentation masks.
Open images with existing masks, correct object boundaries, review annotations,
or draw masks from scratch. Masks can come from any segmentation method that
exports integer label images, including Cellpose and StarDist.

The original time-lapse analysis pipeline remains available as a prototype.
It covers image import, preprocessing, segmentation, tracking, cell interactions,
and fluorescence analysis. The first release of the new editor focuses on mask
correction and annotation.

**Current release: `1.0.1`.** The packaged editor introduced in 1.0.0 opens in a
separate desktop window or a local browser. Python, Jupyter and napari can launch
the same editor. Version 1.0.1 adds the official peach logo to the README and
desktop application. Install from PyPI below, or download a wheel from the
[1.0.1 release](https://github.com/sthsci/CytotoxicVision/releases/tag/v1.0.1).

![CytotoxicVision editor showing synthetic images, two editable mask layers, and one reference image](https://raw.githubusercontent.com/sthsci/CytotoxicVision/main/docs/images/editor.png)

The screenshot shows synthetic images with two mask layers and one reference channel.

## Features

| Task | Current behavior |
| --- | --- |
| Import | NumPy arrays or single-series TIFF/OME-TIFF, with explicit time/channel axes |
| Start annotating | Import integer masks, or create empty mask layers |
| Edit | Paint, erase, draw or replace contours, split, merge, delete, undo and redo |
| Review | Per-object judgments, frame/layer status, reviewer name and notes |
| Inspect | Independent image/mask visibility, intensity limits, colors, opacity, zoom and playback |
| Save | Revision journal with conflict detection and CSV/JSON change logs |
| Export | Full corrected TIFF stacks, or paired image/mask TIFFs for training workflows |
| Use from Python/Jupyter | Open a separate desktop editor window, or start a local browser session |
| Use with napari | Launch the desktop editor from the Plugins menu; inspect saved masks with the viewing companion |

Images stay on the machine running the Python process. The editor serves its
assets locally and needs no account, model download, or GPU. Display adjustments
do not alter the imported pixels. Mask IDs are local to a frame; they are not
tracking identities.

```mermaid
flowchart LR
    I[Images] --> P[Create local project]
    M[Existing masks or empty layers] --> P
    P --> E[Correction editor]
    D[Desktop window] --> E
    B[Local browser] --> E
    J[Python or Jupyter] --> D
    N[napari plugin] --> D
    E --> R[Saved corrections and review history]
    R --> X[Corrected TIFFs and training pairs]
```

## Install and try the demo

Use a separate environment with Python 3.11 or newer. Python 3.13 is a
practical choice for the desktop editor and napari integration. The editor dependencies are installed
with the package; `requirements.txt` is for the original pipeline.

Install the published desktop package in a separate environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install "cytotoxicvision[desktop]==1.0.1"
cytotoxicvision demo demo-project
cytotoxicvision desktop demo-project
```

On Windows, create the environment with `py -3.13 -m venv .venv`, then activate
it with `.venv\Scripts\Activate.ps1` in PowerShell. The remaining commands are
the same. Platform test coverage is documented in [validation](https://github.com/sthsci/CytotoxicVision/blob/main/docs/validation.md).

The editor opens in its own desktop window. Enter a reviewer name, edit a mask,
and select **Save changes**. Close the window when finished. It warns before
discarding unsaved edits. Reopen the same project to continue. To practice creating masks, use
`cytotoxicvision demo empty-project --scratch` instead.

For browser use, the smaller base installation is sufficient:
`python -m pip install "cytotoxicvision==1.0.1"`, followed by `cytotoxicvision edit demo-project`.
The browser server stops with Ctrl+C.

To work from source, activate your environment and run:

```bash
git clone https://github.com/sthsci/CytotoxicVision.git
cd CytotoxicVision
python -m pip install -e ".[desktop]"
```

See the [desktop guide](https://github.com/sthsci/CytotoxicVision/blob/main/docs/desktop.md)
for notebook launch, downloads and window lifetime.

## Open your images and masks

For a time series with one image channel and one mask layer:

```bash
cytotoxicvision create my-project --images images.tif --masks masks.tif \
  --axes TYX --mask-axes TYX --mask-names Cells
cytotoxicvision desktop my-project
```

Omit `--masks` to start with empty masks. Import creates a separate copy of your
inputs and refuses an existing destination. It does not edit the supplied files.

For multichannel data, use Python to name layers and specify which image channel
underlies each mask layer:

```python
import cytotoxicvision as cv

project = cv.create_project(
    "my-project",
    images="images.tif",       # T, C, Y, X
    masks="masks.tif",         # T, C, Y, X; C here means mask layers
    axes="TCYX",
    mask_axes="TCYX",
    channel_names=["Signal A", "Signal B", "Reference"],
    mask_names=["Objects A", "Objects B"],
    image_channels=[0, 1],
    provenance={"model": "Record your segmentation method and version here"},
)
editor = cv.launch_desktop(project)
# Save and close through the editor window.
```

Image channels without a mask layer remain available as references. See
[data formats and import](https://github.com/sthsci/CytotoxicVision/blob/main/docs/data-format.md) for axes, channel mappings,
processed-image comparisons, metadata, and size limits.

## Python, Jupyter and napari

Install desktop and notebook support with
`python -m pip install "cytotoxicvision[desktop,notebook]==1.0.1"`, then open
[the editor notebook](https://github.com/sthsci/CytotoxicVision/blob/main/notebooks/mask_editor.ipynb)
in a local kernel.

```python
import cytotoxicvision as cv

editor = cv.launch_desktop("my-project")
```

This opens a separate desktop window. No browser tab or `%gui qt` command is
needed. The window runs in its own process. Keep the kernel running while
editing, and save and close the window before stopping the kernel. To use a browser
instead, call `cv.launch("my-project")` and keep that kernel running.

Install napari support with `python -m pip install "cytotoxicvision[napari]==1.0.1"`, then run
`napari`. Open **Plugins → CytotoxicVision → Segmentation correction**, select
the project's `project.json`, and click **Run**. The plugin opens the full editor
in a separate desktop window. See the [napari guide](https://github.com/sthsci/CytotoxicVision/blob/main/docs/napari-plugin.md).

The viewing companion remains available as `cytotoxicvision napari my-project`.
In a local notebook:

```python
%gui qt
viewer = cv.open_napari("my-project")
```

The companion displays original images and read-only snapshots of saved masks.
Reopen it to refresh after saving corrections. Both desktop windows and napari
open on the machine running Python. The `%gui qt` command follows
[napari's event-loop guidance](https://napari.org/stable/guides/event_loop.html).

## Save, export and continue analysis

**Save changes** records corrections in the project. **Export corrected masks**
writes all frames and mask layers, including untouched masks and intentional
deletions, together with a manifest and editing history. Unsaved edits are not exported.

```python
export = cv.export_masks("my-project")
print(export["directory"])

cv.export_training(
    "my-project", "training-pairs",
    mask_layer=0,
    frames=[0, 1],
)
```

Training export writes one mapped image channel and one mask layer as TIFF pairs.
The `frames` argument selects the frames to include. If omitted, all frames are
exported, including unreviewed frames. The manifest records their review status.
Review annotations before using them as training data, and configure training
settings in the chosen segmentation tool.

Read the [editing guide](https://github.com/sthsci/CytotoxicVision/blob/main/docs/editor.md) for shortcuts, save behavior and recovery.

## The original pipeline prototype

The prototype remains in [`Cyto-Visual/`](https://github.com/sthsci/CytotoxicVision/tree/main/Cyto-Visual/) and
[`tutorial.ipynb`](https://github.com/sthsci/CytotoxicVision/blob/main/tutorial.ipynb). Its first application was time-lapse imaging
of NK cells, 721.221 targets, and a death reporter. It combines preprocessing,
Cellpose segmentation, CellDetective mask handling, btrack tracking, and
fluorescence/contact analyses. Population summaries remain demonstrations.

![Original CytotoxicVision pipeline schematic](https://raw.githubusercontent.com/sthsci/CytotoxicVision/main/Figures/Cyto_Visual.jpg)

![Original example of tumour-cell fluorescence and migration over time](https://raw.githubusercontent.com/sthsci/CytotoxicVision/main/Figures/animation_Tu_12.gif)

These figures illustrate the prototype workflow. Its downstream analyses are
separate from the current mask editor. The [prototype README](https://github.com/sthsci/CytotoxicVision/blob/main/docs/prototype-readme.md)
contains the original instructions and citation. Running the original tutorial
requires the corresponding inputs and local configuration.

## Development and next steps

See the [roadmap](https://github.com/sthsci/CytotoxicVision/blob/main/docs/roadmap.md) for planned tracking, cell-interaction,
fluorescence and cytotoxicity analyses. The [release guide](https://github.com/sthsci/CytotoxicVision/blob/main/docs/release.md)
covers version `1.0.1`, PyPI installation and Zenodo archiving.

To run the checks:

```bash
python -m pip install -e ".[test]"
python -m pytest -q
npm ci
npm test
python tests/run_browser_checks.py
```

The browser checks use generated projects and Google Chrome. Runtime use of the
editor does not require Node.js or npm. See [validation](https://github.com/sthsci/CytotoxicVision/blob/main/docs/validation.md) for
what has been checked and what still needs evaluation.

## License and citation

CytotoxicVision is licensed under the [MIT License](https://github.com/sthsci/CytotoxicVision/blob/main/LICENSE).

If you use the original pipeline, cite:

> Elephes Sung, Cathal Hosty, Daniel O'Hanlon, & Ruben Perez-Carrasco. (2025).
> *CytotoxicVision*. Zenodo. [doi:10.5281/zenodo.17011641](https://doi.org/10.5281/zenodo.17011641).

For the segmentation editor, cite the version you used. The current release is:

> Elephes Sung, Cathal Hosty, Daniel O'Hanlon, & Ruben Perez-Carrasco. (2026).
> *CytotoxicVision: image and mask review* (Version 1.0.1). Zenodo.
> [doi:10.5281/zenodo.25522798](https://doi.org/10.5281/zenodo.25522798).

Other releases are listed in the
[Zenodo version history](https://doi.org/10.5281/zenodo.17011640).

Citation metadata is provided in [`CITATION.cff`](https://github.com/sthsci/CytotoxicVision/blob/main/CITATION.cff),
with source attribution in [`THIRD_PARTY_NOTICES.md`](https://github.com/sthsci/CytotoxicVision/blob/main/THIRD_PARTY_NOTICES.md).
