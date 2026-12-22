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

`timestamps_s` accepts one finite, non-decreasing timestamp per frame.
`pixel_size_um` accepts a positive scalar for square pixels. Unknown values stay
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
