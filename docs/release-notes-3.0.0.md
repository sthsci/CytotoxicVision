# CytotoxicVision 3.0.0

30 December 2026 · [GitHub release](https://github.com/sthsci/CytotoxicVision/releases/tag/v3.0.0) · [PyPI 3.0.0](https://pypi.org/project/cytotoxicvision/3.0.0/) · [Zenodo 10.5281/zenodo.25788966](https://doi.org/10.5281/zenodo.25788966)

The [concept DOI](https://doi.org/10.5281/zenodo.17011640) links the release series.
The previous version DOI remains assigned to 2.1.1.

CytotoxicVision now connects Segmentation, Tracking and Interactions in Studio.
Two named populations can be analysed with or without a reporter. Contacts-only
analysis is the default; outcome review is optional.

## Workflows

- Review and approve one segmentation per population, then track with real
  BayesianTracker, Trackpy, headless Fiji/TrackMate or constrained Ultrack.
  Approved geometry must remain unchanged.
- Combine aligned segmentation candidates with Ultrack, then correct selected
  boundaries and trajectories. A corrected-mask rerun preserves saved pixels,
  deleted regions and accepted identities, and requires comparison before adoption.
- Save trajectory splits, joins, swaps, broken links, corrected associations and
  lineage decisions as immutable revisions. Changed inputs invalidate dependent
  contacts and exports. Late jobs cannot replace newer work.
- Review repeated and concurrent pair-specific contacts with calibrated mask
  distance, the pairwise fluorescence adaptation or compatible TIMING diagnostics.
  Missing observations and incomplete follow-up remain explicit.
- Record target death separately from contact outcomes and attribution. Shared
  or unresolved involvement does not credit each candidate effector with a kill.
  Reviewed zero-contact cells are retained in cell histories.

## Execution and outputs

Local, SSH, PBS and Slurm profiles use prepared stage tasks, checksum-verified
outputs, persisted receipts, cancellation, collection and selective retry.
The complete workflow coordinator queues candidates within configured resource
limits and releases ready population or movie stages independently. Saved review
gates require explicit approval. A prepared preview freezes inputs before remote
submission. Studio or a later resume call reconciles completions and releases
subsequent stages; it is not a background service.

Collected outputs must pass array, topology, source and setting checks as well
as file hashes. A malformed task is reported without hiding valid siblings.
Exports reject a changed analysis revision as well as changed masks.

Exports include corrected masks, track labels, detection-to-track mappings,
lineage, contact and measurement tables, cell histories and optional outcomes
and deaths. Settings, calibration, source frames, revisions and correction history
are retained. Track-only exports allow analysis to stop after trajectory review.
Reviewed and diagnostic exports remain distinct.

PyVista exports add a PNG and a standalone interactive HTML scene for the selected
frame. Approved cell identities, observed trajectory segments, contact review
states and XY calibration accompany the view. A manifest records the analysis
revision, rendering settings and file hashes. Raised masks use display extrusion;
no volumetric cell shape or contact measurement is inferred. The optional
`visualization` extra supplies the renderer, and the full Docker image includes it.
See [scene exports](source/scenes.rst) and the [published-imaging compatibility
assessment](biro-imaging-compatibility.md).

Existing schema-1 projects open without rewriting imported data. New analysis
uses additive sidecars. See the [migration guide](migration-3.0.md),
[two worked tutorials](source/pipelines.rst), [API](source/analysis_api.rst)
and [methods and citations](source/methods.rst). Historical recording credits,
author order, licensing notices and the 2025 citation are preserved.

## Checks and limits

The [validation record](source/checks.rst) identifies executed software tests,
real optional-backend smoke checks and simulated remote operations. The shared
contact acceptance example exports three episodes, one unique observed death
and no individually attributed kills without additional evidence. A separate
case retains a reviewed cell with no contacts.

Synthetic tests do not establish biological performance. Independent annotations
are still needed for the intended specimen, instrument, sampling interval and
assay. Measurements describe apparent 2D contact; volumetric contact validation
is outside this release. Each checkpoint and device combination requires its own
inference check. A successful base model run does not validate another model.
