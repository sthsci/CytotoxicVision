# Publishing CytotoxicVision

Version **1.0.0** introduces the packaged segmentation editor, desktop window,
Python/Jupyter launch and napari launcher plugin. The original pipeline remains
available as a prototype. GitHub, PyPI and Zenodo provide distinct parts of the
release:

| Service | What it provides | Identifier for this release |
| --- | --- | --- |
| GitHub | Source, release notes and downloadable Python distributions | `v1.0.0` |
| PyPI | Installation through pip | `cytotoxicvision==1.0.0` — publication pending |
| Zenodo | Archived source and a citable record | [10.5281/zenodo.25519709](https://doi.org/10.5281/zenodo.25519709) |

GitHub and Zenodo publication completed on 22 December 2026. The
[PyPI upload](https://github.com/sthsci/CytotoxicVision/actions/runs/51015845636)
passed its build checks but returned `invalid-publisher`: PyPI has no publisher
matching this repository, workflow and environment. Configure the publisher
below, then rerun the upload. The wheel attached to the GitHub release can be
installed while PyPI setup is pending.

## Build and review

Run the checks on the release commit. Keep `pyproject.toml`, the Python API,
`CITATION.cff` and `.zenodo.json` at the same version. Review author names,
source notices, MIT licensing and the [validation record](validation.md).

```bash
python -m pip install -e ".[test]" twine
python -m pytest -q
npm ci
npm test
python tests/run_browser_checks.py
python -m build --outdir dist/1.0.0
python -m twine check dist/1.0.0/*
```

Install the built wheel in a fresh environment outside the checkout. Confirm
desktop launch, correction, save, reopen and export. Check napari discovery from
the wheel as well as the editable installation. Desktop tests run with
`CV_TEST_DESKTOP=1` and the desktop extra installed; Linux CI uses Xvfb.

The [Python Packaging User Guide](https://packaging.python.org/en/latest/tutorials/packaging-projects/)
describes wheel and source-distribution builds.

## GitHub release and Zenodo archive

Before publishing, confirm that Zenodo's GitHub integration is enabled for
`sthsci/CytotoxicVision` and connected to the intended version history. Publish
GitHub release `v1.0.0` from the reviewed commit. Attach the wheel and source
distribution, and use `release-notes-1.0.0.md` for its description.

An enabled Zenodo integration archives published GitHub releases. The
`.zenodo.json` file supplies metadata but does not enable this integration.
See [GitHub's Zenodo guide](https://docs.github.com/en/repositories/archiving-a-github-repository/referencing-and-citing-content).

Verify the completed record's files, version, authors and MIT license. Record
the actual version DOI in the release notes, README and citation metadata.
A version DOI identifies one release; the concept DOI groups its versions.
See [Zenodo's explanation](https://support.zenodo.org/help/en-gb/1-upload-deposit/97-what-is-doi-versioning).
Keep the 2025 prototype citation as a historical reference. Never retag an
existing release to change its contents.

## Configure PyPI Trusted Publishing

The repository includes `.github/workflows/publish.yml`. It builds a chosen
release tag, checks that the tag matches the package version, validates both
distributions, and uploads through PyPI's Trusted Publishing service. No stored
upload token is needed once the publisher is configured.

For the first publication, sign in to PyPI and add a **pending publisher** in
the account's Publishing settings:

| Field | Value |
| --- | --- |
| PyPI project name | `cytotoxicvision` |
| GitHub owner | `sthsci` |
| Repository | `CytotoxicVision` |
| Workflow filename | `publish.yml` |
| Environment | `pypi` |

The PyPI account must be able to create or manage this project. Pending
publishers do not reserve project names. If the project already exists, add
the publisher through that project's Publishing settings instead.
See [PyPI's pending-publisher instructions](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/).

For a TestPyPI rehearsal, configure the same fields on TestPyPI with environment
`testpypi`. TestPyPI has its own account and publisher settings.

## Publish the tagged package

After configuring the publisher, run **Actions → Publish Python package → Run
workflow**. Choose tag `v1.0.0` and target `pypi`, or `testpypi` for a rehearsal.
With the GitHub CLI:

```bash
gh workflow run publish.yml --repo sthsci/CytotoxicVision \
  --ref main -f tag=v1.0.0 -f target=pypi
```

Check that the build and upload jobs finish successfully. Verify the project
page and install the exact published version in a fresh environment:

```bash
python -m pip install "cytotoxicvision[desktop]==1.0.0"
cytotoxicvision demo demo-project
cytotoxicvision desktop demo-project
```

Use `[napari]` for the plugin environment, `[desktop,notebook]` for notebooks, or
the base package for browser-only use. Uploaded distribution filenames cannot
be replaced with different files. If a published package needs a fix, prepare
a new patch version instead of overwriting 1.0.0.

For a manual upload from a configured environment, Twine remains supported:
`python -m twine upload dist/1.0.0/*`. See the [Twine documentation](https://twine.readthedocs.io/en/stable/).
GitHub and Zenodo publication do not themselves upload a package to PyPI.
