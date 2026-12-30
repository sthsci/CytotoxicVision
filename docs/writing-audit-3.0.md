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


## Publication-based imaging compatibility note

Draft mode was applied to `biro-imaging-compatibility.md` and its short link in
`source/pipelines.rst`. The eLife 2020 article, movie captions and licence were
read directly. The 2026 Cell Reports record was verified through the publisher
and PubMed; inaccessible methods and supplementary metadata remain explicitly
unverified. No biological accuracy, successful analysis or raw-data availability
is inferred from a published movie.

The draft separates raw fluorescence from rendered colour, acquisition time
from playback time, and 2D proximity from volumetric contact. It also records
the current two-population limit and treats extrusion as presentation. Published
numbers and identifiers are retained. No media were downloaded, no original
project was changed, and no researcher was contacted for this assessment.

The Academic Humanizer draft audit found no removal patterns, punctuation
dashes, long sentences or undefined coined labels. Its three scope candidates
were reviewed: two state evidential limits and one describes a conditional
software trial. They make no new biological claim.


## Scene export guide

Draft mode was applied to `source/scenes.rst` and its index links. The documented
Studio labels, CLI arguments and revision checks were compared with
`scene_export.py`, `analysis.py`, `__main__.py` and the interface. Renderer
behaviour was checked against its implementation contract; executed graphics
and offline-browser results remain the responsibility of the validation record.

The guide identifies the measured XY footprint and calibration separately from
constant cosmetic extrusion. It retains missing times and trajectory gaps,
distinguishes current contact proposals from reviewed decisions, and avoids
claims of measured depth, cell volume or causal killing. Installation and export
examples use the actual command and API names. No benchmark or biological
performance result is introduced.

The scene-guide audit found no removal patterns or undefined labels. The word
“confirmed” is a named review state. JSON filenames, code parentheses and the
reStructuredText table/step syntax were retained as user instructions; the
plain-text checker’s sentence-length and work-log candidates concern those
formats. The Sphinx build with warnings treated as errors and the whitespace
check passed for the new guide and links.


## Scene summary review

Revision mode was applied to the new scene paragraphs in `README.md` and
`release-notes-3.0.0.md`. Their claims were compared with the export API,
Studio controls and renderer contract. The summaries distinguish the saved
2D masks and XY calibration from cosmetic extrusion. They retain the
requirement for approved identities and make no clinical or biological
performance claim.

The extracted prose passed the Academic Humanizer audit with no removal
patterns, evidence placeholders, undefined labels, punctuation dashes or
sentences above 35 words. No scientific numbers, citations or author order
were changed. The installation statements depend on the matching rendering
extra and Docker dependencies.

Separate integration regressions examine selected-mask changes during export,
late cancellation and agreement between checked and downloaded bytes. These
checks use a fixture renderer; graphics, offline-browser and platform checks
belong in the validation record with their executed results.


## Final scene validation record

The added validation paragraphs were checked against the recorded 480-pass,
9-skip application run, 16 focused export checks, 73 worker/scheduler checks
and executed browser scene test. Counts identify overlapping runs separately.
The Academic Humanizer audit found no removal-pattern candidates or missing
evidence placeholders. Software-test names and reStructuredText tables remain
literal descriptions of the validation record. The release metadata identifies
PNG and interactive HTML as presentations of 2D masks; no measured depth or
biological performance claim was added. The citation date is 30 December 2026.


The frozen candidate was rerun after the empty-frame and worker-corruption
regressions were added: 481 passed and 10 skipped in the base environment,
31 passed with the renderer installed, and 74 passed in the overlapping worker
and scheduler run. The validation page now reports those final observed counts.


The desktop follow-up adds only observed results: four native Qt checks and
an authenticated browser check of both return-navigation modes. Scene guidance
names the separate viewer and Return to Studio control. No scientific measurement
or performance claim changes.

The final standalone HTML check opens the saved download from disk, verifies
rotation, and rejects external network requests. The validation text describes
that browser check separately from the authenticated Studio route.

The Windows validation note records the observed fourth-repetition failure and
the bounded atomic-replacement fix. It does not reclassify the failed candidate
as passing. The imaging compatibility note now follows the primary article's
author listing, Maté Biro. No scientific result or citation identifier changes.

The publication follow-up uses the issued version DOI 10.5281/zenodo.25788966
from the verified public record. It preserves author order, the MIT licence,
the concept DOI and historical citations. Final test counts come from the
490-pass/11-skip run; platform links identify the tested release commit.
All 222 Zenodo files were compared with that tag. No biological validation claim
was added, and the release tag remains unchanged.
