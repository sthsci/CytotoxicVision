**Current README** · [**Legacy README (2025)**](README-legacy.md)

<h1 align="center"><img src="https://raw.githubusercontent.com/sthsci/CytotoxicVision/main/src/cytotoxicvision/icon.png" width="56" height="56" align="middle" hspace="8" alt="CytotoxicVision logo">CytotoxicVision</h1>

<p align="center">
  <a href="https://pypi.org/project/cytotoxicvision/3.0.0/"><img src="https://img.shields.io/badge/PyPI-v3.0.0-285E9C" alt="PyPI v3.0.0"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/python-%3E%3D3.11-3776AB" alt="Python 3.11 or newer"></a>
  <a href="https://github.com/sthsci/CytotoxicVision/actions/workflows/tests.yml"><img src="https://github.com/sthsci/CytotoxicVision/actions/workflows/tests.yml/badge.svg?branch=main" alt="Editor checks"></a>
  <a href="https://github.com/sthsci/CytotoxicVision/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-4B6B88" alt="MIT licence"></a>
  <br>
  <a href="https://doi.org/10.5281/zenodo.25788966"><img src="https://img.shields.io/badge/DOI%20v3.0.0-10.5281%2Fzenodo.25788966-14645F" alt="DOI for v3.0.0 · 10.5281/zenodo.25788966"></a>
  <a href="https://doi.org/10.5281/zenodo.17011640"><img src="https://img.shields.io/badge/DOI%20all%20versions-10.5281%2Fzenodo.17011640-285E9C" alt="DOI for all versions · 10.5281/zenodo.17011640"></a>
</p>

[![CytotoxicVision 3.0: actual Cellpose inference, manual correction, tracking and contact review](https://raw.githubusercontent.com/sthsci/CytotoxicVision/main/docs/images/review-first-3.0.png)](https://github.com/sthsci/CytotoxicVision/releases/download/v3.0.0/CytotoxicVision-3.0-review-first.mp4)

**Recorded 3.0 walkthrough.** Actual Cellpose-SAM inference on synthetic images, saved mask correction, BayesianTracker, trajectory correction, contact review and export. Captions include the full processing wait. [Watch or download](https://github.com/sthsci/CytotoxicVision/releases/download/v3.0.0/CytotoxicVision-3.0-review-first.mp4) · [Both worked tutorials](https://sthsci.github.io/CytotoxicVision/pipelines.html)

The [original 2.1.1 mask-editing recording](https://github.com/user-attachments/assets/c959edc8-7b12-46ba-b0ba-ec46efd65d93) and its [MP4 download](https://github.com/sthsci/CytotoxicVision/releases/download/v2.1.1/CytotoxicVision-Cellpose.mp4) remain available with the original credits.

CytotoxicVision connects segmentation, trajectory correction and pair-specific contact review for two named cell populations. Start with **Contacts only**, or enable **Contacts and outcomes** to review observed deaths and their attribution separately. Original images, candidate masks and correction history are preserved.

Choose **Review masks first** to correct one segmentation per population before tracking. Choose **Combine masks with Ultrack** to combine aligned segmentation candidates, then review the selected boundaries and trajectories. Both routes use the same interaction review and exports. Measurements describe apparent 2D contact; proximity or a reporter change alone does not establish a killing event.

Export approved cells and trajectories as a PyVista PNG and an interactive HTML scene. The scene retains XY calibration and review identities; the raised 2D masks use display extrusion only. See [scene export](docs/source/scenes.rst) and the [assessment of Maté Biro’s published imaging](docs/biro-imaging-compatibility.md).

The 3.0 workflow is documented in the [two worked tutorials](docs/source/pipelines.rst), [interaction methods](docs/source/interactions.rst) and [migration guide](docs/migration-3.0.md). The [3.0.0 archive](https://doi.org/10.5281/zenodo.25788966) has its own version DOI; the concept DOI links the full release series.

[Quick start](#quick-start) · [Use your own data](#use-your-own-data) · [Documentation](https://sthsci.github.io/CytotoxicVision/) · [PyPI](https://pypi.org/project/cytotoxicvision/)

## Quick start

Install the desktop, Cellpose and tracking components in a fresh Python 3.11 environment:

```bash
python -m pip install "cytotoxicvision[desktop,cellpose,tracking,visualization]==3.0.0" "cellpose==4.3"
cytotoxicvision studio images --workspace analysis
```

Replace `images` with an acquisition folder. Studio keeps results in the separate `analysis` workspace. The first Cellpose run downloads the selected weights and can take several minutes on a CPU. Use `cytotoxicvision studio --demo nk-demo` for the licensed mask-editing exercise, or follow the [synthetic two-population tutorials](docs/source/pipelines.rst) for contact analysis.

[Mac launcher and Docker](https://sthsci.github.io/CytotoxicVision/docker.html) · [Installation help](https://github.com/sthsci/CytotoxicVision/blob/main/docs/desktop.md) · [Report a problem](https://github.com/sthsci/CytotoxicVision/issues)

## From a source checkout

From a checkout containing the 3.0 changes, use a separate Python environment:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[desktop,processing,tracking,visualization]"
cytotoxicvision studio images --workspace analysis
```

Open **Segmentation**, prepare one or more named mask layers per population, then open **Tracking**. Save the population mapping and workflow choice. Review and approve masks for the first route, or select candidates for the Ultrack route. Correct and approve trajectories before opening **Interactions**. Confirm or reject contact proposals, complete cell reviews, and export a new results folder. A reviewed cell with no contacts is retained explicitly; an unreviewed cell is never counted as a zero-contact observation.

Ultrack, neural segmentation and headless Fiji use optional workers. See [installation](docs/source/docker.rst) for supported combinations. Local execution keeps analysis on your machine. SSH, PBS and Slurm profiles can run selected stages on a trusted destination after you inspect the transfer list. See [execution and recovery](docs/source/execution.rst). Model weights may be downloaded separately on first use.

[Software checks and limits](docs/source/checks.rst) · [Python APIs](docs/source/analysis_api.rst) · [3.0 release notes](docs/release-notes-3.0.0.md)

## Follow the original mask-editing recording

1. Click **Process** beside `CHP134.ome.tif`. Choose **Cellpose-SAM** with the `cpsam` model. The recording uses a CPU.
2. Set **Batch frames** to `0:8` for frames 0 through 7. Name the layer `Targets` and choose **Green excess** as the source channel.
3. Click **Test segmentation**. Check the preview, then choose **Segment & edit masks**. Play the sequence and return to frame 0.
4. Zoom in on the cluster at the top right. Hold **Alt** or **Option** to hide the masks. Select the shared mask. Use **Split** to separate the upper pair from the lower pair, then split each pair.
5. Toggle **Show starting masks** to compare the outlines. Enter your name and click **Save changes** before choosing **Export corrected masks**.

The export includes `masks_corrected.tif`, a review history and a manifest. Each frame has its own mask IDs. The same mask ID in two frames can refer to different cells. The 3.0 tracking stage assigns separate persistent track identities.

[Full walkthrough and source movies](https://sthsci.github.io/CytotoxicVision/demo.html) · [Editing shortcuts](https://sthsci.github.io/CytotoxicVision/editor.html)

## Use your own data

This command opens the `images` folder and saves the results in `analysis`.

```bash
cytotoxicvision studio images --workspace analysis
```

If you already have a TIFF movie and a matching label stack, import them directly. This example uses one channel with axes in time, height and width order (`TYX`).

```bash
cytotoxicvision create my-project --images images.tif --masks masks.tif --axes TYX --mask-axes TYX
cytotoxicvision desktop my-project
```

Omit `--masks masks.tif --mask-axes TYX` to start with empty masks. Run `cytotoxicvision desktop my-project` again to resume a review.

| Task | Guide |
| --- | --- |
| Import multichannel TIFF, ND2 or CZI files | [Formats and axes](https://sthsci.github.io/CytotoxicVision/import.html) |
| Review two populations, tracks and interactions | [Two complete tutorials](docs/source/pipelines.rst) |
| Export a PNG or interactive PyVista scene | [Scene export](https://sthsci.github.io/CytotoxicVision/scenes.html) |
| Process a batch or compare segmentation methods | [Studio](https://sthsci.github.io/CytotoxicVision/studio.html) |
| Train Cellpose on approved masks and test it on separate fields | [Training and evaluation](https://sthsci.github.io/CytotoxicVision/learning.html) |
| Work in Python, Jupyter or napari | [Python API](https://sthsci.github.io/CytotoxicVision/api.html) · [Editor notebook](https://github.com/sthsci/CytotoxicVision/blob/main/notebooks/mask_editor.ipynb) · [napari](https://github.com/sthsci/CytotoxicVision/blob/main/docs/napari-plugin.md) |

## Legacy pipeline

The original 2025 software for NK–target cell tracking and fluorescence analysis is documented in the [legacy README](README-legacy.md), including the original pipeline schematic, animated single-cell example, scripts and tutorial.

## Citation and licence

Sung, E., Hosty, C., O'Hanlon, D. & Perez-Carrasco, R. (2026). *CytotoxicVision: segmentation, tracking and contact analysis* (version 3.0.0). [Zenodo](https://doi.org/10.5281/zenodo.25788966). The [release series](https://doi.org/10.5281/zenodo.17011640) includes the [2.1.1 archive](https://doi.org/10.5281/zenodo.25532747), which retains its original version DOI.

The software uses the [MIT licence](https://github.com/sthsci/CytotoxicVision/blob/main/LICENSE). The NK cell movies are © 2015 Somanchi SS, McCulley KJ, Somanchi A, Chan LL and Lee DA, *PLOS ONE*, [S1](https://doi.org/10.1371/journal.pone.0141074.s001) and [S2](https://doi.org/10.1371/journal.pone.0141074.s002), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The original 2.1.1 recording shows an excerpt of S1 converted to OME-TIFF with derived channels and edited masks. Use these images for annotation practice. [Credits and conversion details](https://github.com/sthsci/CytotoxicVision/blob/main/THIRD_PARTY_NOTICES.md)

[Validation](https://sthsci.github.io/CytotoxicVision/checks.html) · [Development and testing](https://github.com/sthsci/CytotoxicVision/blob/main/docs/release.md)
