# Editor project format and direct import

This page covers `create_project` and the single-field editor. For folder import, automatic acquisition metadata, multiple positions, Z selection and preprocessing, see the [experiment guide](https://sthsci.github.io/CytotoxicVision/import.html).

The editor currently works with 2D images, optionally repeated over time and
channels. A project contains one image sequence and one or more editable mask
layers. Use one project per field of view. Start with a small representative
sequence before importing a large experiment.

## Axes and labels

| Axis | Meaning |
| --- | --- |
| T | Time/frame index |
| C | Image channel, or mask layer when describing masks |
| Y, X | Image rows and columns |

Two-dimensional arrays default to YX. Higher-dimensional arrays require explicit
axes, for example TYX, CYX, TCYX, or YXTC. TIFF axes are inferred only when its
single series names them using T, C, Y and X. Generic Q/I/S axes are ambiguous;
provide their meaning explicitly. A color TIFF with S samples can be imported
using axes YXC if the samples are intended as channels. Color management is not applied.

True Z stacks, multiple positions and multiple TIFF series must be selected or
converted before import. There is no automatic projection, resampling or frame
broadcasting. Image and mask time/spatial dimensions must match exactly.

Masks must contain integer instance IDs from 0 to 4,294,967,295. Zero is
background. Each object needs its own positive ID. A binary foreground mask
containing many cells will appear as one object if every cell has the same ID.
Probability maps, RGB overlays and polygon tables must be converted to instance
labels first. Cellpose `_seg.npy` dictionaries are not imported directly; export
their label images to TIFF using a trusted tool. IDs remain local to a frame.

If images and masks have the same channel count, the default mapping is one to
one. A single mask layer defaults to image channel 0. Other combinations require
`image_channels`, one zero-based image-channel index per mask layer. Image channels
with no mask layer appear as image-only references. Several mask layers can use
the same underlying image channel.

## Optional metadata and processed images

`timestamps_s` accepts one finite, non-decreasing timestamp or `None` per frame.
`pixel_size_um` accepts a positive scalar for square pixels.
`pixel_size_yx_um=[Y, X]` preserves unequal axis spacing in micrometres. If both
forms are supplied, they must agree. Unknown values stay
unknown; the interface does not invent acquisition times. Physical metadata is
not automatically extracted from OME-TIFF by direct editor import. Keep the source file
and supply metadata explicitly when it is needed downstream.

Pass `processed=` with matching arrays or TIFFs to compare original and processed
images. Supply `processed_axes=` if its layout differs. The editor performs no
preprocessing during import. Intensity limits, brightness, contrast and colors
only affect rendering. Processed and original data remain separate.

`provenance` is a JSON object for the segmentation method/version and any useful
acquisition or preprocessing notes. File imports record the source filename and
checksum. Array imports cannot recover provenance that the caller did not supply.
The manifest records checksums of the imported copies in either case.

## On-disk project

```text
my-project/
  project.json             # axes, names, mappings, metadata, source checksums
  images.npy               # preserved pixels, rearranged to T,C,Y,X
  masks.npy                # immutable starting labels, uint32 T,C,Y,X
  processed.npy            # optional matching processed images
  review/
    corrections.sqlite3    # authoritative saved revision journal
    display_preferences.json
    correction_log.csv     # regenerated from committed revisions
    correction_log.json
    exports/               # complete mask exports and provenance
```

NumPy storage uses ordinary numeric arrays without pickle. Inputs are copied
into a staging directory and published as a project only after validation. The
editor verifies checksums on opening and checks file signatures while running.
Do not alter imported arrays or the manifest in place. To change source data,
create another project. Back up the entire project after closing the editor.

TIFF import decompresses into a temporary memory map; expect disk use for both
the imported copies and temporary data during conversion. Projects open as memory
maps, but a displayed frame and its editing history consume RAM. The current
limit is 16,777,216 pixels per image plane. Many layers or long edit histories can
still require substantial memory. There is no tiled or multiscale renderer yet.
The napari companion materializes its saved label stacks in memory.

ND2 and other vendor formats are not direct imports in this step. Read a selected
2D/time-series array with an appropriate format library, or export TIFF first.
The prototype importer remains available separately; the editor does not depend
on the research project's paths, jobs, environments or result folders.


## Analysis sidecar, schema 1

The 3.0 analysis workflow leaves the editor project schema unchanged. It adds:

```text
my-project/
  analysis/
    revisions.sqlite3       # immutable analysis states with optimistic revision checks
    <immutable arrays>      # hashed frozen masks and selected tracking results
    selected-<id>/          # optional derived editor project for selected boundaries
      project.json
      images.npy
      masks.npy
      review/corrections.sqlite3
    jobs/                   # prepared stage specifications, receipts and returned outputs
```

A state contains `schema_version`, `revision`, `route`, `mode`, `populations`,
`approved_masks`, `tracks`, `contacts`, `assay_presets` and `execution_profiles`.
The route is `review_first` or `combine`; the mode is `contacts` or `outcomes`.
Each population has a stable A/B key, display name, primary layer, candidate layer
indices, optional raw signal channels and a division setting. Candidate layers
must remain separate between populations.

Analysis revisions record parent revision, UTC save time, reviewer, operation,
notes, source identity and a JSON payload. An update supplies its base revision;
a mismatched current revision raises a conflict. Source mask signatures and
population settings are dependencies of frozen masks and tracks. Geometry,
identity or signal changes invalidate dependent analyses. Restoring an earlier
state appends a revision and retains the intervening history.

A detection is identified by population, local frame and segmentation label.
Its track ID identifies a trajectory within that population. `parent` refers to
a track in the same population. Centroids `x` and `y` use image pixel coordinates;
`time_s` and `source_frame` retain acquisition coordinates where known. A missing
detection is not represented by an invented mask. Track-label TIFFs replace the
local label with the persistent track ID for each observed mask.

Interaction snapshots store input hashes, detector settings, all eligible
framewise pair measurements, contact episodes, target signals, death proposals,
reviewed death records, cell review states and decision history. Missing JSON
values are `null`. Contact decisions, outcome decisions and attribution are
separate fields; a unique target death is not duplicated for every preceding
contact. All formulas and CSV columns are documented in the
[interaction reference](source/interactions.rst).

The optional selected-mask descriptor records the derived project checksum,
source tracks, saved mask revision signature, protected identities and a pending
comparison. A saved selected-mask change invalidates earlier tracks until the
corrected geometry has been rerun, compared and adopted. Existing candidate
projects are never edited by this operation. Back up the parent and derived
project together.

Prepared jobs contain validated JSON specifications and ordinary numerical arrays
loaded without pickle. Completion manifests enumerate returned file hashes. A
result must match its source revision and masks before adoption. Credential
material is not stored in a task. See the [execution specification](source/execution.rst)
for task layouts, scheduler receipts and recovery states.

## Reproducible analysis exports

A complete Studio export writes a new directory atomically. It includes
`masks_corrected.tif`, `track_labels.tif`, `tracks.csv`, `lineage.json`, analysis
and mask histories, and `analysis_manifest.json`. An interaction export adds
`contacts.csv`, `measurements.csv`, `signals.csv`, `cell_history.csv`,
`correction_history.json` and `manifest.json`; outcome mode also writes
`outcomes.csv` and `deaths.csv`. The selected-boundary workflow includes
`selected_mask_correction_history.json`.

`analysis_history.json` lists revision headers. `trajectory_correction_history.json`
adds a compact trajectory audit: each event has the analysis and parent revision,
reviewer, UTC time, operation, notes, source identity and before/after mask hashes.
Changed detections are keyed by population, local frame and frame-local label;
`source_frame` preserves the acquisition index. Each change contains the old and
new node values, including track identity and parent. A null old value denotes
an added detection; a null new value denotes removal. Initial tracking provides
the baseline additions. Splits, joins, replacements and restores can therefore
be replayed without exporting every unrelated interaction revision. A change
record is an audit observation, not an approval of that identity.

TIFF axes are TCYX with the two populations as channels. Known Y/X calibration
is preserved; complete known timestamps are written as OME plane times. Partial
timing remains in JSON and table fields rather than being invented for TIFF
planes. Original frame indices, selected Z, channel mappings, package/model
provenance and source revision signatures are recorded in the manifest.

CSV empty fields mean missing values. Lists and objects use JSON within quoted
fields. Spreadsheet formula prefixes in user-authored text are escaped.
`tracks.csv.frame` is the acquisition index and `local_frame` the stored index;
interaction tables use separate local and source frame columns. Do not assume
that the same column name means acquisition coordinates in every table.

Reviewed-only filtering selects current confirmed contacts and completed cell
histories. Supporting tracks and measurements remain available. Diagnostic
exports retain rejected, uncertain and unreviewed proposals. A reviewed cell with
no observed contacts can have an explicit zero; an unreviewed count stays missing.
Existing export destinations are refused. Later corrections do not alter a
previously exported snapshot.


## Complete-workflow plans

The experiment workspace stores `workflow-runs/<id>/plan.json` separately from
individual projects. It freezes route, mode, stopping stage, population-to-layer
mapping, reviewer, stage destination profiles and stage options. Each field
records its source ID, resulting project, job IDs, revision, review boundary,
state and error. Candidate and analysis jobs retain their own task manifests.

`status` is read-only. `advance` reconciles persisted state and schedules ready
work per field; reopening the UI can resume this process. Review approval is an
explicit mutation against the reviewed revision. A completed computational plan
may still require mask, trajectory or interaction review. Cancellation retains
completed results, and retry does not automatically duplicate an ambiguous
remote submission.
