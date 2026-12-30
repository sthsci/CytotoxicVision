# Changelog

## 3.0.0

This release connects segmentation, trajectory review and contact analysis in Studio.

- Added two workflows: approve corrected masks before tracking, or combine aligned candidate masks with Ultrack and review the selected boundaries and trajectories.
- Added real BayesianTracker, Trackpy, headless Fiji/TrackMate and Ultrack adapters, with immutable identity corrections and protected approved geometry.
- Added generic two-population contacts, repeated and simultaneous episodes, calibrated distance, TIMING diagnostics and a documented pairwise fluorescence adaptation.
- Added optional outcome review that separates observed deaths, contact outcomes and individual or collaborative attribution. Reviewed zero-contact cells remain explicit.
- Added stage execution profiles for local, SSH, PBS and Slurm workers, prepared transfer previews, persisted receipts, validated results and selective recovery.
- Added review gates, independent movie progression, selected-boundary correction and comparison before adopting a rerun. Changed evidence invalidates dependent results.
- Added calibrated exports, stable identifiers, cell histories and replayable trajectory corrections. Existing mask projects use additive analysis sidecars.
- Added PyVista PNG and offline interactive HTML exports with calibrated XY, persistent identities, reviewed contact annotations and hashed provenance. Raised 2D masks use display extrusion only.
- Fixed transient Windows status-file replacement failures while another process reads the previous snapshot. Updates remain atomic; persistent errors preserve the previous file and are reported.
- Updated Docker workers, the macOS launcher, installation guidance, two worked tutorials, synthetic examples and the captioned recording.

The [validation record](docs/source/checks.rst) distinguishes executed software and model checks from simulated remote operations. Synthetic examples do not establish biological accuracy. See the [release notes](docs/release-notes-3.0.0.md) and [migration guide](docs/migration-3.0.md).

## Earlier releases

Historical releases and their original notes remain in the [GitHub release history](https://github.com/sthsci/CytotoxicVision/releases). The [legacy README](README-legacy.md) preserves the 2025 pipeline and citation.
