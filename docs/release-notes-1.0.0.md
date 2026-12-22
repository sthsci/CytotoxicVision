# CytotoxicVision 1.0.0: segmentation correction

CytotoxicVision 1.0.0 packages the image and segmentation-mask editor for local
use. Import microscopy images with integer label masks, or start with empty
mask layers. Correct boundaries, annotate objects, review frames and export
complete corrected masks or image/mask pairs for training.

The editor runs in a separate desktop window or a local browser. Python and
Jupyter can launch the desktop window with `cv.launch_desktop(project)`. The
napari Plugins menu includes **CytotoxicVision → Segmentation correction**,
which opens the same editor and preserves its revision journal.

## Install the release wheel

Use a separate environment with Python 3.11 or newer. Python 3.13 is the
recommended starting point for the desktop and napari examples.

```bash
python -m pip install "cytotoxicvision[desktop] @ https://github.com/sthsci/CytotoxicVision/releases/download/v1.0.0/cytotoxicvision-1.0.0-py3-none-any.whl"
cytotoxicvision demo demo-project
cytotoxicvision desktop demo-project
```

For napari, replace `[desktop]` with `[napari]`, run `napari`, and select the
project's `project.json` from the Segmentation correction panel. For browser
use, run `cytotoxicvision edit demo-project`.

## Included in this release

- TIFF/OME-TIFF and NumPy import with explicit axes and arbitrary mask-layer names.
- Empty-mask projects for annotation from scratch.
- Paint, erase, contour editing, split, merge, delete, undo and redo.
- Reviewer notes, frame/object status, revision history and conflict checks.
- Complete corrected-mask TIFF exports and paired training exports.
- Desktop, Python/Jupyter and napari launch, with the existing browser interface retained.

The original time-lapse workflow, tutorial, schematic and animation remain
available as the pipeline prototype. The project retains its MIT license.

## Validation and limits

The regression suite checks imports, corrections, revision conflicts, exports
and input preservation. Real-browser checks exercise the editing controls.
Desktop checks cover save/reopen, TIFF downloads and cancellation of closing
with unsaved edits. See the repository's validation record and release-commit
CI results for platform coverage.

This release edits 2D frames and time series. True 3D editing, direct vendor
formats, large-image performance and generalized downstream analyses remain
outside its validated scope. The napari viewing companion shows saved snapshots;
native napari mask editing and live synchronization are not included.

The source archive for this release is available on
[Zenodo, DOI 10.5281/zenodo.25519709](https://doi.org/10.5281/zenodo.25519709).
It belongs to the existing CytotoxicVision version series,
[DOI 10.5281/zenodo.17011640](https://doi.org/10.5281/zenodo.17011640).
The 2025 DOI, `10.5281/zenodo.17011641`, identifies the original pipeline.
