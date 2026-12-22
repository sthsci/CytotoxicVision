<h1 align="center"><img src="https://raw.githubusercontent.com/sthsci/CytotoxicVision/main/src/cytotoxicvision/icon.png" width="56" height="56" align="middle" hspace="8" alt="CytotoxicVision logo">CytotoxicVision</h1>

https://github.com/user-attachments/assets/7c50f322-dc27-4afa-aad2-7d5149b12b02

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
  <strong><a href="https://sthsci.github.io/CytotoxicVision/demo.html">NK cell demo</a></strong> &nbsp;·&nbsp;
  <a href="https://sthsci.github.io/CytotoxicVision/studio.html">User guide</a> &nbsp;·&nbsp;
  <a href="https://sthsci.github.io/CytotoxicVision/api.html">Python API</a> &nbsp;·&nbsp;
  <a href="https://github.com/sthsci/CytotoxicVision/releases">Releases</a> &nbsp;·&nbsp;
  <a href="#license-and-citation">Cite</a>
</p>

Open a local experiment, preview a segmentation and correct the masks you want to keep.
CytotoxicVision groups acquisitions by donor, treatment or your own folder labels.
Each run retains its original predictions and correction history. You can use approved
examples to fine-tune Cellpose and inspect both models on the same held-out images.

## Quick start

[Watch the screen recording](https://sthsci.github.io/CytotoxicVision/demo.html#screen-recording) · [Download the MP4](https://github.com/sthsci/CytotoxicVision/releases/download/v2.1.1/CytotoxicVision.mp4)

In frame 3, one outline encloses several touching CHP134 targets. The recording shows how to split that mask, save the correction and export all eight frames.

**Start with the [interactive NK cell tutorial](https://sthsci.github.io/CytotoxicVision/demo.html).** Compare six thresholds, separate touching targets and export the masks for eight frames as a TIFF. You can use a CPU without downloading model weights.

For the Mac launcher or Docker, [download and extract the 2.1.1 source](https://github.com/sthsci/CytotoxicVision/archive/refs/tags/v2.1.1.zip). For the Python desktop app, skip to [native installation](#native-python-installation).

**On a Mac**, start Docker Desktop. If you have Apple's command line developer tools, run `bash macos/build.sh` once from the repository root. Double-click `local-data/CytotoxicVision.app` in Finder. Choose **Try demo**, **Open experiment** or **Open mask project**. The workspace opens inside the app. Use **Show output** to find your results and **Project chooser** to return to the launcher. **Resume workspace** reopens the running session.

**From a terminal**, use Docker Desktop or Docker Engine with Compose. Run the following command from the repository root and open the private local link printed by the container.

```bash
docker compose up --build
```

The first build downloads the software. The tutorial asks separately before downloading images. See [Docker setup and model checks](https://sthsci.github.io/CytotoxicVision/docker.html) for storage locations and how to open your own acquisitions.

### Segment targets in NK cell movies

In [Movie S1](https://doi.org/10.1371/journal.pone.0141074.s001), look for the band of green CHP134 cells that touch each other. In [Movie S2](https://doi.org/10.1371/journal.pone.0141074.s002), watch a K562 target break into bright fragments. Calcein marks the targets in green. A single target can produce several masks, so the mask count alone cannot tell you how many targets the NK cells killed.

1. Choose **Download movies · 1.5 MB**. Select **CHP134.ome.tif** and press **Play**.
2. Choose **Try target segmentation**. Studio normalises the **Green excess** channel and applies Otsu thresholding to frames `0:8` (frames 0 to 7).
3. Use **Compare thresholds** to inspect Otsu, Yen, Li, ISODATA, Triangle and Mean. Check your preferred outlines again on frame 7.
4. Click **Segment & edit masks**. Split joined targets, draw missing contours and save each reviewed frame.

© 2015 Somanchi SS, McCulley KJ, Somanchi A, Chan LL and Lee DA, [PLOS ONE](https://doi.org/10.1371/journal.pone.0141074). Both movies are [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). CytotoxicVision converts the rendered MP4s to 8-bit OME-TIFF stacks, retaining red for context and deriving green excess as `max(G - max(R, B), 0)`. Use the demo for annotation practice. Quantitative fluorescence measurements require the original acquisitions. [Credits and conversion details](https://sthsci.github.io/CytotoxicVision/demo.html#nk-source).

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

### Start the tutorial or open your own images

```bash
python -m pip install "cytotoxicvision[desktop,processing]==2.1.1"
cytotoxicvision studio --demo nk-demo
```

The native tutorial uses a dedicated `nk-demo` folder for the movies and creates
`nk-demo-analysis` beside it. Run the tutorial from a private working directory.
Keep movies, analysis results and notebook outputs out of public repositories.
Repeat the command to continue. Add `--browser` to
use the local web interface. Run `cytotoxicvision studio` without a path
to choose an experiment folder in the desktop app.

| Optional extra | Function |
| --- | --- |
| `io` | Nikon ND2, Zeiss CZI, PNG, JPEG and compressed TIFF codecs |
| `processing` | FFmpeg movie decoding, scikit-image preprocessing, thresholding, watershed and object measurements |
| `cellpose` | Cellpose 4 inference, training and model evaluation |
| `stardist` | StarDist 2D inference with TensorFlow |
| `all` | Desktop, readers and both segmentation engines on compatible platforms |

For example, run `python -m pip install "cytotoxicvision[desktop,io,cellpose]==2.1.1"`.
Pretrained models may download weights on first use. For a read-only source folder
use `cytotoxicvision studio images --workspace analysis`. The studio supports 2D
and time series, with explicit selection or projection of Z stacks.

### Python example

Use `create_nk_demo` to fetch both PLOS movies or reuse a verified import.
For offline use, pass `source_dir="originals"` with the two publisher files
`pone.0141074.s001.mp4` and `pone.0141074.s002.mp4` in that directory.

```python
import cytotoxicvision as cv

root = cv.create_nk_demo("nk-demo")
experiment = cv.open_experiment(root, workspace="nk-demo-analysis", folder_levels=["dataset"])
if not experiment.records:
    experiment.rescan()
first, second = experiment.select(error=None)
layer = dict(name="Targets", channel="Green excess", steps=cv.Pipeline().normalize().steps,
             method="threshold", params={"algorithm": "otsu"})
raw, processed, masks = cv.preview(experiment, first, layer, frame=0)
print(cv.quality(masks))
project, = cv.run_batch(experiment, [first], [layer], frames=range(8))
```

The [tutorial notebook](https://github.com/sthsci/CytotoxicVision/blob/v2.1.1/notebooks/experiment.ipynb) compares six thresholds
and opens a review project. The [Python API](https://sthsci.github.io/CytotoxicVision/api.html) covers
folder selection, preprocessing, segmentation and training.

### Start with existing masks

For a saved CytotoxicVision project, choose its directory in **Open mask project**
on the Mac app. With the native desktop installation, run
`cytotoxicvision desktop my-project`. For the browser editor, run
`cytotoxicvision edit my-project` and stop the local server with Ctrl+C
after you save the corrections. If you have standalone TIFF masks, see
[Open your images and masks](#open-your-images-and-masks).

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
covers version `2.1.1`, PyPI installation and Zenodo archiving.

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

CytotoxicVision software uses the [MIT License](https://github.com/sthsci/CytotoxicVision/blob/main/LICENSE). The tutorial movies are separately licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

For analyses carried out with version 2.1.1, cite the following release.

> Sung, E., Hosty, C., O'Hanlon, D., & Perez-Carrasco, R. (2026).
> *CytotoxicVision: microscopy experiments and segmentation* (Version 2.1.1) [Computer software]. Zenodo.
> [https://doi.org/10.5281/zenodo.25532747](https://doi.org/10.5281/zenodo.25532747).

If you used an earlier version, cite the corresponding record in the
[Zenodo version history](https://doi.org/10.5281/zenodo.17011640), including
[version 2.1.0](https://doi.org/10.5281/zenodo.25530910),
[version 2.0.0](https://doi.org/10.5281/zenodo.25527218), the
[standalone editor 1.0.1](https://doi.org/10.5281/zenodo.25522798) and the
[original 2025 pipeline](https://doi.org/10.5281/zenodo.17011641).

Citation metadata is provided in [`CITATION.cff`](https://github.com/sthsci/CytotoxicVision/blob/main/CITATION.cff),
with source attribution in [`THIRD_PARTY_NOTICES.md`](https://github.com/sthsci/CytotoxicVision/blob/main/THIRD_PARTY_NOTICES.md).
