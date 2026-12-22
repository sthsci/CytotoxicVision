# Validation of the experiment studio

See the [validation record](source/checks.rst) for the Mac app, Docker,
thresholding and model checks. The [2.1.1 browser test](https://github.com/sthsci/CytotoxicVision/actions/runs/51093000260)
exercises the [NK-cell tutorial](source/demo.rst) with both published movies.
Mask counts cannot establish how many target cells were killed.

## Version 2.0

The 2.0 workflow tests use generated acquisitions. They exercise layered masks,
Z projections, shared calibration, channel mapping, source immutability,
approval rules, grouped splitting, model comparisons and exports.
A Chromium test follows three synthetic donors from folder import through
watershed, manual approval and creation of a training, validation and test split.
All ten [checks on the 2.0.0 release commit](https://github.com/sthsci/CytotoxicVision/actions/runs/51062266322)
passed. They covered Python 3.11 and 3.13 and desktop launches on Linux,
macOS and Windows, together with the browser workflow on Linux.

A local check on one Nikon ND2 acquisition compared three time points against
the nd2 reader. A simulated CZI reader covers multiple scenes. Real CZI files
and additional instrument configurations still need validation.
Local CPU tests exercised Cellpose 4.0.9 and StarDist 0.9.1 with cached
weights. A two-epoch synthetic Cellpose test saved and reloaded weights and
generated comparison outputs. Both models missed the held-out synthetic
object. This test provides no evidence of improved accuracy. Validate every
new model against independent annotations from the intended acquisition setting.

## Historical editor checks

# Validation record

Local checks completed on 22 December 2026 on macOS (Apple Silicon).
They establish the behavior of the 1.0.0 editor on synthetic examples.
Annotation accuracy and biological validity require separate evaluation.

| Check | Result |
| --- | --- |
| Python regression suite | 24 tests passed on Python 3.14 |
| JavaScript engine and interaction suite | 52 tests passed on Node.js 26 |
| Real browser, imported masks | 8 checks passed in Chrome: editing, save, reload, history, navigation and export |
| Real browser, scratch masks | 1-layer and 5-layer projects created, saved and reopened without altering the next frame |
| Jupyter desktop example | All 3 example code cells executed in a local Python 3.14 kernel; an additional assertion verified that the desktop process loaded its image frame |
| Optional napari companion | Real napari 0.10.1 / Qt window opened and rendered on Python 3.13; 3 image layers and 2 non-editable saved-mask layers verified |
| Desktop window | 2 GUI checks passed on macOS / Python 3.13: save/reopen, TIFF download, cancelled download, unsaved-close cancellation and input preservation |
| Napari plugin | Installed manifest validated with npe2; the napari 0.10.1 panel launched the full editor in a separate desktop window |
| Distribution | Source archive and wheel pass Twine checks; a clean wheel installation passes both desktop tests and manifest/import validation outside the checkout |
| Packaged browser assets | All 6 served assets returned successfully from the clean wheel |
| Input preservation | Import, save and export tests leave source pixels and imported baseline files unchanged |
| Research source protection | All 1,656 recorded source-file and Git metadata fingerprints matched the pre-copy baseline |

The browser checks use temporary generated projects and exercise actual pointer
and keyboard handlers. No research images or annotation databases are used.
For the released implementation, CI passed on Python 3.11/3.13 across macOS,
Linux and Windows. Desktop checks on Python 3.13 passed on all three operating
systems, and the Chromium check passed on Ubuntu. Results are linked from
[pull request 2](https://github.com/sthsci/CytotoxicVision/pull/2).

The Qt offscreen backend failed to create an OpenGL context on this Mac.
The subsequent native-window check passed, including a rendered screenshot.
Headless napari rendering is not claimed.

Not evaluated here: independent-user usability, annotation agreement, large-image
performance, direct vendor-format import, true 3D editing, or downstream tracking
and cytotoxicity analysis. The napari companion is a saved snapshot. The plugin launches the full editor
in a separate desktop process. The original pipeline was preserved, but its old notebook and full
scientific workflow were not rerun.

Runtime reports and screenshots are generated under the ignored
`test-artifacts/` directory. Reproduce the browser checks with
`python tests/run_browser_checks.py`; they require the npm test dependency and
Google Chrome, or `CV_BROWSER_CHANNEL=chromium` with Playwright Chromium installed.

## Version 1.0.1 logo checks

The official peach artwork and installed PNG are byte-for-byte identical.
A clean wheel installation launched from outside the checkout set the Qt
application icon before constructing the first window; the window inherited
that icon. Checks covered 16, 32, 64, 128, 256 and 512 logical pixels at device
pixel ratios 1 and 2. Transparent corners were preserved, with expected edge
antialiasing at 16 physical pixels. Both existing desktop regression tests passed.
The README header was visually checked on light and dark backgrounds.
All 10 [release-commit CI jobs](https://github.com/sthsci/CytotoxicVision/actions/runs/51034059443)
passed, covering Python 3.11/3.13 across macOS, Linux and Windows, desktop checks
on all three platforms, and the browser check on Ubuntu.
A fresh installation from PyPI was checked outside the checkout: the packaged
logo matched the official image, all six editor assets were served, corrected-mask
and training exports completed, and npe2 validated the plugin with imports.
The GitHub and PyPI distribution checksums match. The Zenodo source archive
contains both the original artwork and the identical packaged icon.

Actual macOS Dock appearance could not be visually confirmed because computer-use
access to the Dock timed out. Direct PyCharm launch and Windows/Linux icon
appearance were not checked. No CytotoxicVision `.app` bundle was found to update.
