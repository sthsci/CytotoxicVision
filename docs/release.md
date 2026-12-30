# Publishing CytotoxicVision 3.0.0

The release candidate is developed on `development/3.0`. Publication requires a
reviewed commit with passing application, documentation and container checks.
The release record must distinguish local checks, CI results and public-service
verification. Historical notes for [2.1.1](release-notes-2.1.1.md) remain available.

The stable release tag is `v3.0.0`. `pyproject.toml`, the Python version, Studio,
the launcher bundle, citation and Zenodo metadata must agree. The concept DOI is
`10.5281/zenodo.17011640`; the 2.1.1 version DOI `10.5281/zenodo.25532747` must never
be assigned to 3.0. A new version DOI is recorded only after checking Zenodo.

## Validate the candidate

Run the Python and JavaScript suites, the editor, Studio, interaction, complete
workflow and selected-boundary browser checks, and Sphinx with warnings as errors.
Optional tracker/model checks require their installed environments. Preserve exact
checkpoint/device records, and distinguish synthetic execution checks from
biological validation. See [validation](source/checks.rst) and the
[model execution records](model-checks-3.0.json).

```bash
python -m pytest -q
npm test
python tests/run_browser_checks.py
python tests/run_studio_checks.py
python tests/run_analysis_checks.py
python tests/run_workflow_checks.py
CV_TEST_ULTRACK_PYTHON=/path/to/worker/python python tests/run_combined_checks.py
CV_TEST_ULTRACK_PYTHON=/path/to/worker/python python tests/run_selected_checks.py
python -m sphinx -W -b html docs/source build/site
python -m build --outdir dist/3.0.0
python -m twine check dist/3.0.0/*
```

Install the wheel in a fresh environment outside the checkout and run
`python -I tests/check_distribution.py`. The publication workflow repeats this
check on the exact wheel it uploads. Check the desktop and napari entry points,
Docker read-only input mounts, restart recovery and the native launcher. The
macOS bundle is ad-hoc signed, not Developer ID signed or notarised.

Review the archive contents for source assets, worker code and licence notices.
Exclude model caches, experimental data, credentials, local paths and the private
development brief. Keep public tutorial inputs synthetic or appropriately licensed.

## Publish once

Push reviewable commits, open the pull request and let the normal repository
checks and protections run. Tag the exact checked commit. Before creating a
release, check GitHub and PyPI for an existing 3.0.0 release and check whether
another publishing run is active. Do not replace an immutable tag or repeat an
upload that has already started.

Publishing the stable GitHub release `v3.0.0` invokes `.github/workflows/publish.yml`.
It validates the tag and version, builds both distributions, checks the fresh
wheel, publishes through the existing PyPI Trusted Publisher in environment
`pypi`, and attaches those same archives to GitHub. Prerelease versions are rejected.
Manual dispatch is recovery only after verifying that no normal upload is in flight.
Attach the verified captioned tutorial and the labelled platform-specific launcher
archive. Record asset hashes.

The existing Zenodo GitHub release hook belongs to the established concept series.
Let the integration finish before considering any manual action. Do not create a
second deposit for the same release.

## Verify the public result

Check the release commit, workflow conclusion, asset hashes, PyPI package/version,
fresh installation from PyPI, Pages documentation and tutorial links. Inspect the
Zenodo record and its archive, including author order, MIT licence, version DOI and
concept linkage. Update citation metadata, README and release notes with the issued
DOI in a follow-up commit. Do not retag the release to insert it.

If a service is blocked, retain the tested commit and artefacts and report the
specific missing action. A pushed branch is not a published or verified release.
