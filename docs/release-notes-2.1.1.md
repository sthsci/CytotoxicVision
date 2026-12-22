# CytotoxicVision 2.1.1

[Interactive NK cell tutorial](https://sthsci.github.io/CytotoxicVision/demo.html) · [Mac and Docker setup](https://sthsci.github.io/CytotoxicVision/docker.html) · [Notebook](https://github.com/sthsci/CytotoxicVision/blob/v2.1.1/notebooks/experiment.ipynb)

[PyPI 2.1.1](https://pypi.org/project/cytotoxicvision/2.1.1/) · [Zenodo 10.5281/zenodo.25532747](https://doi.org/10.5281/zenodo.25532747)

[Watch the Cellpose recording](https://sthsci.github.io/CytotoxicVision/demo.html#screen-recording) · [Download the MP4](https://github.com/sthsci/CytotoxicVision/releases/download/v2.1.1/CytotoxicVision-Cellpose.mp4)

In the NK cell demo, Cellpose draws one outline around four touching CHP134 targets. The recording shows how to separate them, check the edits and export all eight frames.

```bash
python -m pip install "cytotoxicvision[desktop,cellpose]==2.1.1" "cellpose==4.0.9"
cytotoxicvision studio --demo nk-demo
```

For macOS or Docker, extract the [source ZIP](https://github.com/sthsci/CytotoxicVision/archive/refs/tags/v2.1.1.zip) and follow the setup guide. Use a new demo folder to keep older reviews intact.

## What changed

- The new demo downloads two PLOS movies on demand (1.5 MB total). It checks both files before conversion and can reuse a verified import offline.
- The previous tutorial importer has been retired. Python users can call `cv.create_nk_demo("nk-demo")` and pass `nk_demo=True` to `launch_studio`.
- The player shows frame numbers. The two 8-bit channels, Green excess and Red, come from rendered MP4s. They are suitable for annotation practice. The original acquisition data would be needed for calibrated measurements.

## Movie credits

© 2015 Somanchi SS, McCulley KJ, Somanchi A, Chan LL and Lee DA, *PLOS ONE* 10, e0141074. [Movie S1](https://doi.org/10.1371/journal.pone.0141074.s001) and [Movie S2](https://doi.org/10.1371/journal.pone.0141074.s002) use [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). CytotoxicVision converts the videos to OME-TIFF stacks, retaining red and calculating green excess as `max(G - max(R, B), 0)`. The software remains MIT licensed.
