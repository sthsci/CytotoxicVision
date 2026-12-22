# Validation record

Local checks completed on 22 December 2026 on macOS (Apple Silicon).
These checks cover the 1.0.0 editor. These checks establish software behavior
on synthetic examples, not annotation accuracy or biological validity.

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
The repository includes CI for Python 3.11/3.13 on macOS, Linux and Windows, plus
an Ubuntu Chromium check. Desktop CI covers Python 3.13 on all three operating systems. Consult the pull request for the current CI results;
configuration alone is not evidence that an operating system passed.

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
