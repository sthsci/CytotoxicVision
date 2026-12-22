# CytotoxicVision 1.0.1: peach logo

CytotoxicVision 1.0.1 uses the official peach logo in the README and desktop
application. The installed package includes the original 1024 × 1024 PNG with
its colours and transparency preserved. Qt loads the icon independently of the
working directory and sets it before the first editor window is created.

The README shows the logo beside the title and provides PyPI installation
commands. Alternative artwork and the previous icon remain in the repository.
Editing, saving, exports and the napari launcher retain their existing behavior.

## Install or update

```bash
python -m pip install --upgrade "cytotoxicvision[desktop]==1.0.1"
cytotoxicvision demo demo-project
cytotoxicvision desktop demo-project
```

Use a new destination for the demo, or open an existing project with the desktop
command. Use `[napari]` for the napari plugin and `[desktop,notebook]` for Jupyter.
The wheel and source distribution are also attached to the GitHub release.

## Validation

The packaged image matches the official artwork byte for byte. Local checks
verified icon loading outside the checkout, application setup before the first
window, window-icon inheritance, and 12 size/display-density combinations.
The README header was visually checked on light and dark backgrounds. Both
existing desktop regression tests passed on macOS. All 10
[release-commit CI jobs](https://github.com/sthsci/CytotoxicVision/actions/runs/51034059443)
passed, including desktop checks on macOS, Linux and Windows.
A fresh PyPI installation passed icon loading, editor-asset serving, exports
and napari manifest/import validation outside the checkout.

Actual macOS Dock appearance and direct PyCharm launch were not visually
confirmed. Windows and Linux icon appearance were not checked locally. No
CytotoxicVision `.app` bundle was present to update. The
[validation record](https://github.com/sthsci/CytotoxicVision/blob/main/docs/validation.md)
records the checks and broader editor limits.

The release retains the MIT license and belongs to the
[existing Zenodo version series](https://doi.org/10.5281/zenodo.17011640).
The source archive is available at [DOI 10.5281/zenodo.25522798](https://doi.org/10.5281/zenodo.25522798).
