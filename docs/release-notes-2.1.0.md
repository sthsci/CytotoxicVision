# CytotoxicVision 2.1.0

[HeLa tutorial](https://sthsci.github.io/CytotoxicVision/demo.html) · [Mac app and Docker](https://sthsci.github.io/CytotoxicVision/docker.html) · [Python API](https://sthsci.github.io/CytotoxicVision/api.html) · [Notebook](https://github.com/sthsci/CytotoxicVision/blob/v2.1.0/notebooks/experiment.ipynb)

[PyPI 2.1.0](https://pypi.org/project/cytotoxicvision/2.1.0/) · [Zenodo DOI 10.5281/zenodo.25530910](https://doi.org/10.5281/zenodo.25530910)

Compare six threshold methods on a single microscopy frame, edit the resulting masks and export a labelled TIFF. The guided example uses eight frames from the MitoCheck Consortium’s Fluo-N2DL-HeLa time-lapse recordings.

## Start the demo

**Mac and Docker.** Extract the [source ZIP](https://github.com/sthsci/CytotoxicVision/archive/refs/tags/v2.1.0.zip). On macOS 13 or later with Docker Desktop and Apple’s command line tools, run `bash macos/build.sh` in the extracted folder. Open `local-data/CytotoxicVision.app` and choose **Try demo**. The launcher requires the source folder. For Docker Compose on other platforms, run `docker compose up --build` and open the private local link.

**Python desktop.** Use Python 3.11 or newer and a new folder for the recordings.

```bash
python -m pip install "cytotoxicvision[desktop,processing]==2.1.0"
cytotoxicvision studio --demo raw
```

Review the [Cell Tracking Challenge conditions](https://celltrackingchallenge.net/datasets/) before downloading. The app fetches the [official archive](https://celltrackingchallenge.net/2d-datasets/) directly. No movies or challenge annotations are bundled. The previous synthetic demo remains available through the Python fixture functions.

## What changed

- Preview 95 preprocessing operations with parameter guidance. Correct uneven illumination and compare original and processed signals side by side.
- Choose among 15 threshold rules, including manual, local, multi-level and hysteresis methods. Inspect object size and raw intensity measurements before running a batch.
- Open the original mask editor directly from a run. Each new segmentation keeps prior runs and their corrections intact.
- Run Cellpose-SAM and StarDist inside the CPU Docker environment. First use may download model weights. Test a backend in **Models** before running a batch.

The editor operates on 2D frames. Object IDs identify regions within each frame. The [validation record](https://sthsci.github.io/CytotoxicVision/checks.html) describes the software checks and limits. Evaluate accuracy on independently annotated images from your own experiment.
