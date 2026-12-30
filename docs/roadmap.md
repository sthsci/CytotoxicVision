# Development roadmap

The 3.0 development workflow connects segmentation, mask correction, tracking,
trajectory correction and interaction review. The [two tutorials](source/pipelines.rst)
cover both routes: approved masks with a selected tracker, and Ultrack selection
from aligned candidate segmentations. The original editor, training workflow,
Python API and legacy 2025 pipeline remain available.

## Implemented analysis stages

Two named populations have separate candidate layers and optional raw signal
channels. BayesianTracker, Trackpy, headless Fiji/TrackMate and Ultrack have explicit
adapters; a nearest-distance baseline is labelled separately. Saved trajectory
operations and selected-boundary correction use immutable revisions. Corrected
geometry and accepted identities are checked before a compared rerun is adopted.

Contacts can be repeated or concurrent. Mask distance, a documented pairwise
fluorescence adaptation and compatible pooled-well TIMING measurements preserve
missing observations, timing limits and evidence. Optional death observations,
contact outcomes and attribution remain separate. Reviewed zero-contact cells
are retained; unreviewed histories do not become zero observations.

Local, SSH, PBS and Slurm profiles share prepared tasks, completion manifests and
collection rules. Manual review remains a boundary between stages. The
[execution guide](source/execution.rst) distinguishes tested local behaviour,
controlled scheduler simulations and live remote checks that still need an
authorised test destination.

## Scientific validation and scale

Priorities are independent annotations from the intended experiments, held-out
movies or donors, and blinded assessment of segmentation boundaries, identity
switches, false and missed contacts, temporal bounds, death observations and
attribution disagreement. Synthetic acceptance examples verify software rules;
they do not estimate biological accuracy. See the [validation protocol](source/interactions.rst).

Additional work includes representative CZI instruments, joint optional-library
installations, device-specific inference for each checkpoint, large-acquisition
memory and runtime measurements, and independent-user usability. Timing, masks,
fluorescence and lineage must be validated together before interpreting contact
or killing histories quantitatively.

Full volumetric annotation and calibrated 3D contact measurement remain separate
milestones. The present analysis uses one 2D plane or an explicit projection;
projected overlap can arise from cells at different depths. Native napari editing
and a signed, notarised standalone macOS distribution also remain separate work.

## Assisted workflows

A local language-model assistant remains a feasibility study. Start with help
for documented actions. Proposed analysis changes would need visible inputs,
reviewable outputs, a separate execution boundary and an action log. Model
memory, latency, licence and error rates require evaluation. No chatbot or
arbitrary generated-code execution is part of this release.

## Publication

Publish only the tested commit and its validated distributions. Verify GitHub,
PyPI, Pages and the archived Zenodo version independently. Preserve the 2025
prototype citation and historical release identifiers. A DOI identifies an
archive; it does not establish novelty, scientific validity or usability.
