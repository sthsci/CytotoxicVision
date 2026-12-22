# CytotoxicVision

CytotoxicVision is being developed into a set of tools for time-lapse image analysis.
The original repository is the **prototype of the full pipeline**: image import,
preprocessing, segmentation, tracking, and analysis of cell interactions and fluorescence.
We are now refining that workflow one step at a time.

**The first step is the mask editor.** Open images with existing instance masks,
correct their boundaries, review individual objects, or draw masks from scratch.
The editor accepts masks independently of the segmentation method that produced
them, provided they are supplied as integer label images. Cellpose or StarDist
outputs can therefore be used after exporting their label arrays or TIFF files.

This branch is a development preview (`0.2.0.dev0`). It is not a published PyPI
release or a new Zenodo deposit. See the [release checklist](docs/release.md).

![CytotoxicVision editor showing synthetic images, two editable mask layers, and one reference image](docs/images/editor.png)

The screenshot uses generated images. No research images or annotations are bundled.

## What works in this step

| Task | Current behavior |
| --- | --- |
| Import | NumPy arrays or single-series TIFF/OME-TIFF, with explicit time/channel axes |
| Start annotating | Import integer masks, or create empty mask layers |
| Edit | Paint, erase, draw or replace contours, split, merge, delete, undo and redo |
| Review | Per-object judgments, frame/layer status, reviewer name and notes |
| Inspect | Independent image/mask visibility, intensity limits, colors, opacity, zoom and playback |
| Save | Revision journal with conflict detection and CSV/JSON change logs |
| Export | Full corrected TIFF stacks, or paired image/mask TIFFs for training workflows |
| Use from Python/Jupyter | Start the same editor in a local browser tab |
| Use with napari | Open original images and a read-only snapshot of saved masks in a native window |

Images stay on the machine running the Python process. The editor serves its
assets locally and needs no account, model download, or GPU. Display adjustments
do not alter the imported pixels. Mask IDs are local to a frame; they are not
tracking identities.

```mermaid
flowchart LR
    I[Images] --> P[Create local project]
    M[Existing masks or empty layers] --> P
    P --> E[Browser editor]
    J[Python or Jupyter] --> E
    E --> R[Saved corrections and review history]
    R --> X[Corrected TIFFs and training pairs]
    P --> N[napari companion]
    R --> N
```

## Install and try the demo

Use a separate environment with Python 3.11 or newer. Python 3.13 is a suitable
starting point if you also want the optional napari companion. The old
`requirements.txt` belongs to the prototype pipeline; it is not needed for the editor.

From a checkout of this development branch:

```bash
git clone https://github.com/sthsci/CytotoxicVision.git
cd CytotoxicVision
# Check out the editor development branch when reviewing its pull request.
git switch codex/editor-launch
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
cytotoxicvision demo demo-project
cytotoxicvision edit demo-project
```

On Windows, create the environment with `py -3.13 -m venv .venv`, then activate
it with `.venv\Scripts\Activate.ps1` in PowerShell. The remaining commands are
the same. Platform test coverage is documented in [validation](docs/validation.md).

The terminal prints a local address and opens the editor. Enter a reviewer name,
edit a mask, and select **Save changes**. Stop the server with Ctrl+C when finished.
Reopen the same project to continue. To practice creating masks, use
`cytotoxicvision demo empty-project --scratch` instead.

## Open your images and masks

For a time series with one image channel and one mask layer:

```bash
cytotoxicvision create my-project --images images.tif --masks masks.tif \
  --axes TYX --mask-axes TYX --mask-names Cells
cytotoxicvision edit my-project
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
editor = cv.launch(project)
# Keep the process running while editing. Call editor.close() when finished.
```

The reference channel remains available for viewing. Channel names do not imply a
cell type or analysis method. See [data formats and import](docs/data-format.md)
for array axes, preprocessing comparisons, metadata, and practical limits.

## Python, Jupyter and napari

Install notebook support with `python -m pip install -e ".[notebook]"`, then open
[the editor notebook](notebooks/mask_editor.ipynb) in a local Jupyter kernel.

```python
import cytotoxicvision as cv

editor = cv.launch("my-project", open_browser=False)
editor  # Jupyter displays a link to the same browser editor.
```

Keep the kernel alive while editing. Use `editor.close()` to stop the server.
The editor opens in its own tab; it is not an embedded notebook widget.

For the optional native viewing companion, install
`python -m pip install -e ".[napari]"`. In a notebook:

```python
%gui qt
viewer = cv.open_napari("my-project")
```

Or run `cytotoxicvision napari my-project` in a terminal. The companion shows
original images and saved mask snapshots. Reopen it after saving new corrections.
It does not currently save edits or mirror the browser's editing tools. Its window
opens on the machine running the kernel; this is intended for local notebooks.
The `%gui qt` command follows [napari's event-loop guidance](https://napari.org/stable/guides/event_loop.html).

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
Frame selection is explicit in this example. If omitted, all frames are exported,
including unreviewed frames; review status is recorded in the manifest. These files
do not become validated ground truth merely by being exported. Model-specific
training settings remain the responsibility of the training workflow.

Read the [editing guide](docs/editor.md) for shortcuts, save behavior and recovery.

## The original pipeline prototype

The prototype remains in [`Cyto-Visual/`](Cyto-Visual/) and
[`tutorial.ipynb`](tutorial.ipynb). Its first application was time-lapse imaging
of NK cells, 721.221 targets, and a death reporter. It combines preprocessing,
Cellpose segmentation, CellDetective mask handling, btrack tracking, and
fluorescence/contact analyses. Population summaries remain demonstrations.

![Original CytotoxicVision pipeline schematic](Figures/Cyto_Visual.jpg)

![Original example of tumour-cell fluorescence and migration over time](Figures/animation_Tu_12.gif)

These figures describe the prototype. They do not imply that all those analyses
are exposed in the new editor. The [archived prototype README](docs/prototype-readme.md)
retains the original instructions and citation. The old tutorial may require
local paths, inputs, and configuration that are not distributed here.

## Development and next steps

The [roadmap](docs/roadmap.md) separates the current editor from proposed work:
tracking, conjugation analysis, fluorescence dynamics, death-event annotation,
and the number of targets killed per NK cell. Fiji is deferred to step 1.2.
An optional local language-model assistant is a later feasibility study.

To run the checks:

```bash
python -m pip install -e ".[test]"
python -m pytest -q
npm ci
npm test
python tests/run_browser_checks.py
```

The browser checks use generated projects and Google Chrome. Runtime use of the
editor does not require Node.js or npm. See [validation](docs/validation.md) for
what has been checked and what still needs evaluation.

## License and citation

The project retains its [MIT license](LICENSE). MIT permits broad reuse,
including commercial and proprietary use. This supports the goal of an open
scientific tool, but does not prevent closed-source reuse. A named-organization
exclusion such as MIT + NO CLAUDE would make the project source-available rather
than OSI open source. The [license decision](docs/license.md) explains the options.

For work based on the original pipeline, retain its citation:

> Elephes Sung, Cathal Hosty, Daniel O'Halon, & Ruben Perez-Carrasco. (2025).
> *CytotoxicVision*. Zenodo. [doi:10.5281/zenodo.17011641](https://doi.org/10.5281/zenodo.17011641).

For this unreleased editor, record the repository commit used. The old DOI does
not archive the new code. A release DOI will be added after a reviewed GitHub
release is deposited in Zenodo. Machine-readable metadata is in
[`CITATION.cff`](CITATION.cff); copied-code attribution is in
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
