# Development roadmap

Version 2.0 connects acquisition import, preprocessing, instance segmentation,
review, model fine-tuning and comparison. The [studio guide](source/studio.rst)
describes the current workflow. The [1.x editor](editor.md) remains available
for self-contained image and mask projects.

Priorities for further validation include representative CZI files from
different instruments, joint installations of TensorFlow and PyTorch,
and performance measurements on large acquisitions and accelerators.
Volumetric annotation, native napari editing and Fiji integration remain
separate design questions.

## Tracking and scientific analysis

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
