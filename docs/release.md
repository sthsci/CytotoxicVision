# Releasing CytotoxicVision 1.0.0

Version **1.0.0** marks the first release of the packaged segmentation editor.
The original pipeline remains available as a prototype. The package version,
Python API, citation file and proposed Zenodo metadata are set to `1.0.0`.
This preparation does not publish a package, create a GitHub release or deposit
an archive in Zenodo.

| Service | What it provides | Release identifier |
| --- | --- | --- |
| GitHub | Source, documentation and release notes | `v1.0.0` tag |
| PyPI | Installable Python wheel and source distribution | `cytotoxicvision==1.0.0` |
| Zenodo | Archived source release and citation | DOI assigned to the deposited version |

## 1. Review the release candidate

Work from `main` in the CytotoxicVision checkout. Confirm that its CI checks pass
and review the [validation record](validation.md). Try import, correction, save,
reopen and export on representative images. Check that array axes and layer
names match the intended data. The existing tests use synthetic projects;
independent-user evaluation and large-image performance remain to be assessed.

Review author order, source notices, the MIT license and the limitations in the
README. Keep `pyproject.toml`, `cytotoxicvision.__version__`, `CITATION.cff` and
`.zenodo.json` at the same version. Prepare release notes that distinguish the
working browser editor and napari viewing companion from planned integrations.
Remove the README's pending-release wording when preparing the final release
commit, and add the actual release date to `CITATION.cff`.

The first release does not require a registered napari plugin. The current
companion can already open saved masks from Python, Jupyter or the terminal.
The [plugin guide](napari-plugin.md) describes the next integration step.

## 2. Build and check the distributions

Activate the project environment, then run:

```bash
python -m pip install build twine
python -m build --outdir dist/1.0.0
python -m twine check dist/1.0.0/*
```

The directory should contain `cytotoxicvision-1.0.0-py3-none-any.whl` and
`cytotoxicvision-1.0.0.tar.gz`. Inspect their metadata and confirm that the wheel
contains the viewer's HTML, JavaScript and CSS. Install the wheel in a fresh
environment outside the checkout and repeat the README demo, including saving
and exporting a correction. Check the rendered package description on TestPyPI;
the workflow diagram uses Mermaid, which may appear as code outside GitHub.

The [Python Packaging User Guide](https://packaging.python.org/en/latest/tutorials/packaging-projects/)
explains the build and upload tools.

## 3. Test the PyPI upload

Create a TestPyPI account and an upload token in its web interface. TestPyPI and
PyPI are separate services with separate accounts and credentials. Upload only
the two artifacts in the version-specific directory:

```bash
python -m twine upload --repository testpypi dist/1.0.0/*
```

When Twine prompts, use `__token__` as the username and the TestPyPI token as the
password. Do not place the token in a source file or command-line argument.

In a fresh environment, install the runtime dependencies from PyPI, then the
candidate from TestPyPI:

```bash
python -m pip install "numpy>=1.26" "tifffile>=2024.8.30"
python -m pip install --index-url https://test.pypi.org/simple/ --no-deps cytotoxicvision==1.0.0
```

Run the demo from outside the source checkout. If the uploaded candidate needs
changes, use a distinct test version for another rehearsal. An uploaded
distribution filename cannot simply be replaced with different contents.

## 4. Publish the reviewed version on PyPI

Use a PyPI account authorized to publish `cytotoxicvision`. Verify the package
name in PyPI before release; its availability is not reserved by this repository.
Use a PyPI upload token when Twine prompts:

```bash
python -m twine upload dist/1.0.0/*
```

Publish the same artifacts that passed the installation check. After publication,
users can install and launch the editor without cloning the repository:

```bash
python -m pip install cytotoxicvision==1.0.0
cytotoxicvision demo demo-project
cytotoxicvision edit demo-project
```

Notebook and napari dependencies remain optional:

```bash
python -m pip install "cytotoxicvision[notebook,napari]==1.0.0"
```

For automated releases, use PyPI's [Trusted Publishing](https://docs.pypi.org/trusted-publishers/using-a-publisher/)
with GitHub Actions. Configure the exact owner (`sthsci`), repository
(`CytotoxicVision`), workflow filename and publishing environment in PyPI.
A new project can use a [pending publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/).
No publishing workflow or account configuration is included in this release
preparation; the commands above describe the manual route.

## 5. Archive the release with Zenodo

Before publishing the GitHub release, sign in to Zenodo with the repository
owner's GitHub account and enable `sthsci/CytotoxicVision` in Zenodo's GitHub
settings. Confirm that the repository is connected to its existing software
record so that the new release belongs to the intended version history.
The `.zenodo.json` file supplies metadata; it does not activate the integration.

In GitHub, create a release from the reviewed `main` commit with tag `v1.0.0`
and title **CytotoxicVision 1.0.0: segmentation correction**. Include installation
instructions, supported inputs, validation results and known limits. If PyPI
publication succeeded, link to that version. Publishing the GitHub release
triggers Zenodo's archive when the integration is enabled.
See [GitHub's Zenodo guide](https://docs.github.com/en/repositories/archiving-a-github-repository/referencing-and-citing-content).

Check the completed Zenodo record: source files, version, authors, MIT license,
version DOI and concept DOI. Use the version DOI when citing this exact release;
the concept DOI identifies the software across versions. Add the verified DOI
to the README and citation metadata in a follow-up commit. If the archived copy
must also contain its own DOI, arrange a DOI reservation and deposition workflow
before tagging. Do not invent a DOI or retag a published release to change its
contents.

Keep the 2025 prototype citation, `10.5281/zenodo.17011641`, as a historical
reference. It does not by itself archive the new editor. GitHub, PyPI and Zenodo
publication are separate steps; verify each one before announcing the release.
