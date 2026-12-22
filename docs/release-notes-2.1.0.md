# CytotoxicVision 2.1.0

[PyPI 2.1.0](https://pypi.org/project/cytotoxicvision/2.1.0/) · [Zenodo DOI 10.5281/zenodo.25530910](https://doi.org/10.5281/zenodo.25530910)

This version introduced the desktop studio and threshold comparison.
Its original tutorial has been retired. No microscopy movies were bundled.
For the [current NK cell tutorial](https://sthsci.github.io/CytotoxicVision/demo.html),
use CytotoxicVision 2.1.1 or later.

## What changed

- Preview 95 preprocessing operations with parameter guidance. Correct uneven illumination and compare original and processed signals side by side.
- Choose among 15 threshold rules, including manual, local, multi-level and hysteresis methods. Inspect object size and raw intensity measurements before running a batch.
- Open the original mask editor directly from a run. Each new segmentation keeps prior runs and their corrections intact.
- Run Cellpose-SAM and StarDist inside the CPU Docker environment. First use may download model weights. Test a backend in **Models** before running a batch.

The editor operates on 2D frames. Object IDs identify regions within each frame. The [validation record](https://sthsci.github.io/CytotoxicVision/checks.html) describes the software checks and limits. Evaluate accuracy on independently annotated images from your own experiment.
