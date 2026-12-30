# Compatibility with Maté Biró’s published imaging

The group’s immune–tumour imaging is a plausible application for CytotoxicVision.
Compatibility depends on the original images and acquisition metadata. This
assessment concerns public publications; none of their movies has been analysed
in CytotoxicVision for this assessment.

## An illustrative contact and outcome example

**Video 3 of Galeano Niño et al., eLife 2020** shows three hours of 3D imaging
with OT1 cytotoxic T lymphocytes displayed in green, cognate tumour cells in
purple and propidium iodide in red. The caption gives a 50 µm scale bar. The
article lists an 11.8 MB MP4 and a CC BY 4.0 licence. This is a suitable example
to inspect when choosing a compatibility trial.
[Primary article, Video 3 and licence](https://pmc.ncbi.nlm.nih.gov/articles/PMC7669268/)

The public materials include rendered movies, numerical source tables and code.
A deposit of the original multichannel volumetric images was not identified in
this review. Original images underlying Video 3 would be preferable to the
rendered movie. [Data availability](https://pmc.ncbi.nlm.nih.gov/articles/PMC7669268/)

A trial could assign CTLs to population A, individually resolved tumour cells
to B and the original propidium-iodide channel to the target reporter. It would
need separate raw channels, actual acquisition timestamps, X/Y pixel calibration,
Z positions or spacing, and the identity of the selected plane or projection.
Review segmentation, identities and target visibility through follow-up before
interpreting contacts or outcomes. A reporter change alone does not assign a kill.

## Limits of the current analysis

- Contacts are measured in one 2D plane or projection. Cells separated in Z can
  overlap in a projection. Leaving a plane creates a missing observation, which
  cannot establish separation, survival or death.
- Rendered RGB movie components are not independent quantitative fluorescence
  channels. A movie demonstration would require conversion to image frames and
  explicit rendered-data provenance. Playback frame rate must not substitute
  for the biological sampling interval; calibration must be verified separately.
- Dense tumour regions may not contain separable target boundaries. A tumour-mass
  boundary cannot be interpreted as the boundary of an individual target cell.
- An experiment containing NK cells, CTLs and tumour cells requires separate
  pairwise analyses in the current two-population implementation. Contact
  measurements alone cannot establish chemokine-mediated recruitment.
- Extruding 2D masks into a 3D rendering is a presentation operation. It supplies
  neither measured cell depth nor volumetric contact evidence.

## The newer NK-cell study

Cremasco et al., **Natural killer cells swarm and cross-recruit cytotoxic T cells
via CCR5**, Cell Reports 45, 117415 (2026), is directly relevant. Its publication
record and the publisher’s open-access/Creative Commons designation were
verified. The full methods and supplementary files were inaccessible through
the web reader used for this assessment. Exact channels, sampling intervals,
voxel sizes, raw-data access and supplement-specific licence therefore remain
unverified. [Publisher](https://www.sciencedirect.com/science/article/pii/S2211124726004936)
[PubMed record](https://pubmed.ncbi.nlm.nih.gov/42217183/)

The eLife study’s separate [swarming-analysis code](https://github.com/marknormanread/TcellSwarming)
is published under GPL v3. Its recruitment metrics are not implemented in
CytotoxicVision. A compatibility trial would establish software behaviour on
the selected material; independent annotations are needed to assess biological
measurement accuracy.
