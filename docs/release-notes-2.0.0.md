# CytotoxicVision 2.0.0

22 December 2026 · [GitHub](https://github.com/sthsci/CytotoxicVision/releases/tag/v2.0.0) · [PyPI](https://pypi.org/project/cytotoxicvision/2.0.0/) · [Zenodo DOI 10.5281/zenodo.25527218](https://doi.org/10.5281/zenodo.25527218)

Open a folder of microscopy movies, check segmentation on a representative frame and correct masks in the same application. Users can now fine-tune Cellpose on approved annotations and compare the result with the original model on held-out fields.

## Try the studio

Use a new directory for the six synthetic movies. The example uses watershed and requires no model download.

```bash
python -m pip install "cytotoxicvision[desktop,processing]==2.0.0"
cytotoxicvision studio --demo microscopy-demo
```

Run `cytotoxicvision studio` to choose a folder. Add the `io`, `cellpose` or `stardist` extras as needed. The [studio guide](https://sthsci.github.io/CytotoxicVision/studio.html) covers installation and the [Python API](https://sthsci.github.io/CytotoxicVision/api.html) includes examples and parameter definitions.

## What changed

- Map nested folders to donors, treatments and other experimental variables. Check metadata, import group labels from CSV and detect identical files.
- Read TIFF, OME-TIFF, numbered TIFF sequences, ND2, CZI, PNG and JPEG with the appropriate readers. Select a position, time range, Z section or projection.
- Save per-layer preprocessing recipes. Compare the original and processed image, preview Cellpose, StarDist or watershed, then apply the settings to selected fields.
- Keep earlier predictions and manual corrections when repeating segmentation. Inspect object counts, area, diameter, coverage and border contacts over time.
- Split approved examples by donor or field. Inspect training and validation losses, export plots and compare original and tuned predictions with instance metrics and error overlays.

Existing editor projects and Python launchers remain supported. The editor works on 2D planes over time. Instance IDs are local to a frame. Readers depend on the acquisition layout and installed codecs. CZI support has synthetic test coverage and needs further checks on real acquisitions. The model tests check software behaviour and do not establish an improvement in segmentation accuracy.
