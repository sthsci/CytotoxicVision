# Development roadmap

The prototype established the full workflow. Development now focuses on usable,
testable steps, beginning with annotation. The research project remains an
independent consumer; its data, environments, scripts and publication results
are not changed by this migration.

## Step 1.1: segmentation editor, version 1.0.0

Keep the current browser interface and editing engine. Package its reusable
review and export functions, accept arbitrary mask-layer names, and support
empty masks. Provide Python/Jupyter launch, a synthetic example, a desktop window, a napari launcher and viewing
companion, and a documented project format.

Before a public release, review the interface with representative data, run
cross-platform checks, and confirm source attribution and release metadata. The
goal is an easier annotation workflow. Comparative claims about Fiji or other
editors require a user evaluation; none are made for this release.

## Step 1.2: interoperability

The [napari launcher plugin](napari-plugin.md) opens the current correction
editor in a separate desktop window. Native editing and live synchronization
are separate additions to evaluate after the 1.0.0 release.

Fiji integration is deferred. Decide its scope after the editor workflow has
been evaluated. A narrow bridge that exchanges images and integer label masks
may be sufficient; a separate Java editing engine is not assumed.

Evaluate whether napari needs journal-backed editing, synchronization or just
viewing. The current companion opens saved snapshots. Any editing integration
must preserve source immutability, label IDs, review metadata and conflicts.

## Step 2: tracking and scientific analysis

Add tracking as a separate stage that consumes reviewed masks. Frame-local IDs
must become explicit track identities with documented handling of missing frames,
merges, splits and ambiguous assignments. Keep the prototype available as a
reference while validating each generalized component.

Candidate downstream analyses include cell conjugation/contact duration,
per-cell fluorescence trajectories, death-event annotation, and targets killed
per NK cell. Each needs a stated definition, time calibration, uncertainty rules,
and representative validation. A contact or reporter change alone should not be
silently treated as proof of a killing event. Broader fluorescence or
thermodynamic interpretations need an explicit measurement model first.

## Step 3: distribution and assisted workflows

Consider a standalone application installer after installation friction with
the Python desktop launcher has been measured. Keep Python and notebook access to the same core rather than maintaining
independent implementations of the editing rules.

A local language-model assistant is an optional feasibility study. Start with
help and explanations of documented actions. Later, proposed actions could show
their target images and expected outputs before execution. Generated code would
need a separate execution boundary, an action log, and explicit control over
filesystem access. Model memory, latency, license and error rates need evaluation.
No chatbot, model download or autonomous code execution is included now.

## Publication

Publish a versioned editor release after review. Confirm that Zenodo archives
that exact release before advertising its DOI. Keep the 2025 pipeline citation
and the editor release citation distinct. A DOI identifies an archived software
version; it does not establish novelty, scientific validity or usability by itself.
