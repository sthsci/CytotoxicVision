<h1 align="center"><img src="https://raw.githubusercontent.com/sthsci/CytotoxicVision/main/src/cytotoxicvision/icon.png" width="56" height="56" align="middle" hspace="8" alt="CytotoxicVision logo">CytotoxicVision</h1>

<p align="center"><strong>Microscopy experiments, segmentation and human review</strong></p>

<p align="center">
  <a href="https://pypi.org/project/cytotoxicvision/"><img src="https://img.shields.io/pypi/v/cytotoxicvision?color=285E9C" alt="PyPI version"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/python-%3E%3D3.11-3776AB" alt="Python 3.11 or newer"></a>
  <a href="https://github.com/sthsci/CytotoxicVision/actions/workflows/tests.yml"><img src="https://github.com/sthsci/CytotoxicVision/actions/workflows/tests.yml/badge.svg?branch=main" alt="Editor checks"></a>
  <a href="https://github.com/sthsci/CytotoxicVision/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-4B6B88" alt="MIT license"></a>
  <a href="https://doi.org/10.5281/zenodo.17011640"><img src="https://img.shields.io/badge/DOI-10.5281%2Fzenodo.17011640-285E9C" alt="Zenodo DOI"></a>
</p>

<p align="center">
  <strong><a href="#quick-start">Quick start</a></strong> &nbsp;·&nbsp;
  <a href="https://sthsci.github.io/CytotoxicVision/studio.html">User guide</a> &nbsp;·&nbsp;
  <a href="https://sthsci.github.io/CytotoxicVision/api.html">Python API</a> &nbsp;·&nbsp;
  <a href="https://github.com/sthsci/CytotoxicVision/releases">Releases</a> &nbsp;·&nbsp;
  <a href="#license-and-citation">Cite</a>
</p>

Open a local experiment, preview a segmentation and correct the masks you want to keep.
CytotoxicVision groups acquisitions by donor, treatment or your own folder labels.
Each run retains its original predictions and correction history. You can use approved
examples to fine-tune Cellpose and inspect both models on the same held-out images.

![CytotoxicVision editor showing synthetic images, two editable mask layers, and one reference image](https://raw.githubusercontent.com/sthsci/CytotoxicVision/main/docs/images/editor.png)

<p align="center"><sub>Synthetic demonstration: two editable mask layers and one reference image channel.</sub></p>

## Quick start

**2.1 development preview.** The published 2.0.0 package does not include the Docker launcher. For this branch, install Docker Desktop or Docker Engine with Compose and run the following command from the repository root.

```bash
docker compose up --build
```

Open the local sign-in link printed by the container. On a Mac with command line developer tools, run `bash macos/build.sh` once and double-click `local-data/CytotoxicVision.app` in Finder. Choose **Try demo**, **Open experiment** or **Open mask project**. [Docker setup and model checks](docs/source/docker.rst) explain what is downloaded and where results are stored.

To test the complete workflow, select a field, choose **Process & segment → Even illumination**, then **Test segmentation → Segment & edit masks**. The original editor opens with the predicted labels. Save a review status for each layer, return to **Mask editor** and choose the reviewed fields for training. [Fine-tuning and comparison](docs/source/learning.rst) explains how to keep donors separate and apply a trained model to the remaining fields.

### Native Python installation

Use Python 3.11 or newer. Python 3.11 is a good starting point for optional microscopy and neural-network packages.
Desktop checks run on macOS, Windows and Linux. See the
[validation record](https://github.com/sthsci/CytotoxicVision/blob/main/docs/validation.md) for coverage and limits.

<details>
<summary>Create a separate Python environment (recommended)</summary>

On macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

On Windows, in PowerShell:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
```

</details>

### Start with raw images

```bash
python -m pip install -e ".[desktop,processing]"
cytotoxicvision studio --demo microscopy-demo
```

The demo creates a new folder with six synthetic OME-TIFF movies. Select **Control** fields,
choose **Process selection**, add **Percentile normalisation** and **Gaussian**, then **Test segmentation**.
Choose **Run selection** and open **Edit masks** under **Mask editor**. To reopen the example,
run `cytotoxicvision studio microscopy-demo`. Run `cytotoxicvision studio` to choose another
folder, or `cytotoxicvision studio microscopy-demo --browser` for the local web interface.

| Optional extra | Function |
| --- | --- |
| `io` | Nikon ND2, Zeiss CZI, PNG, JPEG and compressed TIFF codecs |
| `processing` | scikit-image preprocessing, watershed and object measurements |
| `cellpose` | Cellpose 4 inference, training and model evaluation |
| `stardist` | StarDist 2D inference with TensorFlow |
| `all` | Desktop, readers and both segmentation engines on compatible platforms |

For example, run `python -m pip install "cytotoxicvision[desktop,io,cellpose]"`.
Pretrained models may download weights on first use. For a read-only source folder
use `cytotoxicvision studio images --workspace analysis`. The studio supports 2D
and time series, with explicit selection or projection of Z stacks.

### Python example

```python
import cytotoxicvision as cv

experiment = cv.open_experiment("microscopy-demo")
fields = experiment.select(condition="Control")
recipe = cv.Pipeline().normalize().gaussian(sigma=1)
layer = dict(name="Cells", channel="Blue", steps=recipe.steps, method="watershed")
raw, processed, masks = cv.preview(experiment, fields[0], layer)
print(cv.quality(masks))
projects = cv.run_batch(experiment, fields, [layer], frames=[0, 1])
```

See the [example notebook](https://github.com/sthsci/CytotoxicVision/blob/main/notebooks/experiment.ipynb),
[API reference](https://sthsci.github.io/CytotoxicVision/api.html) and
[training guide](https://sthsci.github.io/CytotoxicVision/learning.html).

### Start with existing masks

Install the desktop editor and open its annotation demo.

```bash
python -m pip install "cytotoxicvision[desktop]"
cytotoxicvision demo demo-project
cytotoxicvision desktop demo-project
```

The editor opens in its own window. Enter a reviewer name, edit a mask and
select **Save changes**. Close and reopen the same project to continue. The
editor warns before discarding unsaved edits. Use a new destination for each
demo; to practice drawing masks from scratch, run
`cytotoxicvision demo empty-project --scratch`.

For browser use, install the base package with `python -m pip install cytotoxicvision`,
then run `cytotoxicvision edit demo-project`. Stop the browser server with Ctrl+C.
The [desktop guide](https://github.com/sthsci/CytotoxicVision/blob/main/docs/desktop.md)
covers notebook launch, downloads and window lifetime.

## Correction editor features

| Workflow | What you can do |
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
`python -m pip install "cytotoxicvision[desktop,notebook]"`, then open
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

Install napari support with `python -m pip install "cytotoxicvision[napari]"`, then run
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
Use `cv.training_dataset` for a snapshot restricted to approved annotations with a grouped split.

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
requires the corresponding inputs and local configuration. Its dependencies are
listed in `requirements.txt`; the editor installs its own dependencies through pip.


## Development and next steps

See the [roadmap](https://github.com/sthsci/CytotoxicVision/blob/main/docs/roadmap.md) for planned tracking, cell-interaction,
fluorescence and cytotoxicity analyses. The [release guide](https://github.com/sthsci/CytotoxicVision/blob/main/docs/release.md)
covers version `2.0.0`, PyPI installation and Zenodo archiving.

For help or bug reports, [open an issue](https://github.com/sthsci/CytotoxicVision/issues)
with your package version, operating system and steps to reproduce the problem.

To work from source, activate a Python environment and run:

```bash
git clone https://github.com/sthsci/CytotoxicVision.git
cd CytotoxicVision
python -m pip install -e ".[desktop]"
```

To run the checks:

```bash
python -m pip install -e ".[test]"
python -m pytest -q
npm ci
npm test
python tests/run_browser_checks.py
python tests/run_studio_checks.py
```

The browser checks use generated projects and Google Chrome. Runtime use of the
editor does not require Node.js or npm. See [validation](https://github.com/sthsci/CytotoxicVision/blob/main/docs/validation.md) for
what has been checked and what still needs evaluation.

## License and citation

CytotoxicVision is licensed under the [MIT License](https://github.com/sthsci/CytotoxicVision/blob/main/LICENSE).

For analyses carried out with version 2.0.0, please cite the archived release.

> Sung, E., Hosty, C., O'Hanlon, D., & Perez-Carrasco, R. (2026).
> *CytotoxicVision: microscopy experiments and segmentation* (Version 2.0.0) [Computer software]. Zenodo.
> [10.5281/zenodo.25527218](https://doi.org/10.5281/zenodo.25527218).

If you used an earlier version, cite the corresponding record in the
[Zenodo version history](https://doi.org/10.5281/zenodo.17011640), including the
[standalone editor 1.0.1](https://doi.org/10.5281/zenodo.25522798) and the
[original 2025 pipeline](https://doi.org/10.5281/zenodo.17011641).

Citation metadata is provided in [`CITATION.cff`](https://github.com/sthsci/CytotoxicVision/blob/main/CITATION.cff),
with source attribution in [`THIRD_PARTY_NOTICES.md`](https://github.com/sthsci/CytotoxicVision/blob/main/THIRD_PARTY_NOTICES.md).
