# Editor release checklist

This is an unreleased development preview. No GitHub release, PyPI publication,
Zenodo deposition or replacement DOI has been created by these code changes.

Before release:

1. Review the editor on representative, non-sensitive data. Confirm the import
   axes, channel mapping, empty-mask workflow, exports and recovery behavior.
2. Run the test suite and installation checks on macOS, Linux and Windows. Review
   the limits recorded in `validation.md`, including large-image performance.
3. Confirm author order, contributions, source notices and the retained MIT license.
4. Update the package version and `CITATION.cff` together. Build an sdist and wheel;
   install the wheel in a clean environment and run the packaged demo.
5. Confirm the repository is enabled in the maintainer's Zenodo GitHub settings.
   Publish a reviewed GitHub release only after the preceding checks.
6. Verify Zenodo's completed deposit, version, files, authors and license. Record
   the new version DOI and concept DOI from the actual record. Add them to the
   README and citation metadata without changing the archived prototype citation.

The `.zenodo.json` file supplies proposed deposit metadata; it does not enable
the GitHub integration or create a deposit. GitHub's [citation guide](https://docs.github.com/en/repositories/archiving-a-github-repository/referencing-and-citing-content)
describes enabling the repository and archiving subsequent releases. The existing
2025 DOI does not automatically archive this untagged editor branch.
