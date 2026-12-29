# Documentation review for the 3.0 development snapshot

This record applies the Academic Humanizer audit to scientific explanations,
interface guidance and tutorials. It distinguishes implemented behaviour,
synthetic acceptance tests, historical release checks and biological validation.

## Audit before revision

| Location | Finding | Evidence and revision |
| --- | --- | --- |
| README introduction; Sphinx index | Segmentation-only scope and statement that cells cannot be tracked are obsolete. | `analysis.py`, `tracking.py`, `interactions.py` and focused integration tests support three connected workstations. Describe their actual review gates. |
| README quick start and citation | Version 2.1.1 commands, recording and DOI remain valid historical material. | Preserve the original author order, links, licence and 2025 reference. Label the older recording and distinguish development installation from a published release. |
| Studio guide | Installation and stage guidance omit tracking, candidate combination and remote execution. | Describe optional backends, explicit file transfer and selected-mask comparison. Link installation details maintained with the worker configuration. |
| Roadmap | Tracking, contact review and headless Fiji were future work. | Move implemented work to the current capabilities list. Retain biological validation, volumetric work and performance measurements as open work. |
| Validation pages | Earlier counts and platform checks concern older releases. | Preserve those entries verbatim. Add a dated development snapshot with separate real, simulated and unavailable checks. |
| Project format | Scalar calibration and complete timestamps omit new additive metadata. | Document Y/X spacing, partial times, immutable sidecars and original-frame mappings without claiming an irreversible schema migration. |
| Interaction methods | Proximity, reporter signal and contact duration can be overinterpreted. | State the discrete distance convention, exact score equations, missing-data rules, censoring and separate death attribution. Do not infer a causal kill from contact. |
| TIMING explanation | The primary paper does not specify the normalising denominator in section 2.6. | Preserve the published ring weighting and explicitly identify the application's total-signal convention and pairwise adaptation. |
| Workflow coordinator and reporter controls | Saved preview, per-population readiness and observation states need explicit wording. | Match `workflow_runs.py`, `workflow_joint.py` and current UI labels. State that Studio or an API call must reconcile later stages; retain reporter proposals as unreviewed evidence. |
| Worker collection and exports | File hashes alone could be read as proof of scientifically valid output. | Describe structural validation and revision checks, with the executed malformed-output and stale-export tests. Do not infer biological validity. |
| New tutorials | Synthetic cell paths and reporter transitions could be read as experimental results. | Label every example synthetic and distinguish generated reference identities from tracker-assigned IDs. |

## Evidence rules used in the revision

Software claims point to callable interfaces, saved formats or executed tests.
A dependency being available does not establish successful inference for every
checkpoint or device. A synthetic smoke check establishes execution and invariants,
not segmentation accuracy, contact accuracy or cytotoxicity validity. No biological
accuracy values, donor counts, experimental observations or release DOIs are invented.

## Change log

Revisions use concise instructions and consistent terms for detections, tracks,
contact episodes, observed death and attribution. Outdated future-tense descriptions
are replaced with the implemented behaviour. Uncertainty remains explicit. Historical
numbers, equations, author order and citation identifiers are preserved. New test
counts are labelled by their development snapshot. Existing recording credits and
the original 2025 prototype citation remain intact.

The final export review added a trajectory audit because revision headers alone
could not reconstruct old and new identities outside the workspace. The audit
retains source/local frames and reviewer evidence. A synthetic replay test covers
splitting, reconnecting and restoring a trajectory; it does not evaluate identity
accuracy in experimental data.

The recording description reports the whole measured processing wait, including startup and collection. It makes no inference-throughput or accuracy claim. The changelog names observable changes and links their validation limits.

The release README now gives 3.0 installation commands and features the recorded synthetic workflow. Historical media and the 2.1.1 DOI remain explicitly identified. A release-specific 3.0 DOI is added only after inspecting the issued Zenodo record.

The final candidate counts identify the actual local suite (450 passed, 6 skipped), JavaScript (52 passed) and the overlapping execution audit (91 passed). The first passing Docker CI run is linked by its own identity; it is not presented as validation of a later commit. Native Windows and live cluster evidence remain separate.
