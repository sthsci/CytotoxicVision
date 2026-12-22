# Editing and reviewing masks

Open a project, enter your name, and select a mask layer in **Active editing
channel**. Editing affects only that layer in the current frame. A layer selected
under **Layers shown** changes display controls; it does not change the active
editing layer.

| Action | Gesture or shortcut |
| --- | --- |
| Select | Click an object; Shift-click to select several (1 or V) |
| Pan | Space + drag, or Move image (2 or H) |
| Paint | Drag to create or extend the selected object (3 or B) |
| Erase | Select an object, then erase its pixels (4 or E) |
| Draw contour | Click boundary points and press Enter, or draw freehand (5 or P) |
| Replace contour | Select one object, then draw its new boundary (6 or R) |
| Split | Select one object and draw a line across it (7 or X) |
| Merge | Select objects, then Merge or Enter (8 or M) |
| New object | New cell button, 9 or N |
| Delete | Delete, or Cmd+Backspace on a Mac keyboard |
| Undo / redo | Cmd/Ctrl+Z and Cmd/Ctrl+Shift+Z |
| Save | Save changes or Cmd/Ctrl+S |
| Compare images alone | Hold Option/Alt; release to restore masks |
| Navigate | Arrow keys; J/K/L for backward/pause/forward playback |
| Zoom | Scroll/pinch, +/−; 0 fits the image |

Painting preserves neighboring labels. The brush diameter applies to paint and
erase; split uses a one-pixel cut. An incomplete cut leaves the object unchanged.
Escape cancels an unfinished stroke or clears selection. Keyboard shortcuts pause
while typing in fields. Undo/redo applies to edits in the current loaded frame;
the persistent journal records saved revisions, but is not a cross-session undo stack.

## Review and save

Mark individual objects correct, incorrect or uncertain. Record a frame/layer
status and notes when needed. Changes to an object's pixels clear its earlier
object judgment so an altered boundary is not silently treated as reviewed.

**Save changes** saves dirty mask layers with the reviewer name, timestamp,
source-mask checksum and action journal. Display preferences save automatically;
mask edits require an explicit save. Unsaved edits are protected by navigation
and page-close prompts, but browser or computer failure can still lose them.

If a save request is interrupted, retry it from the same tab. Repeated requests
with the same identifier do not create duplicate revisions. If another tab has
saved a newer revision, the stale save is rejected. Reopen the frame to use the
new baseline; do not edit the database to force a conflicting revision.

**Reset this channel to original** restores its starting masks as an unsaved,
undoable action. For a project created from scratch, the original is empty.
**Discard unsaved changes** reloads the last saved state. Deleting every object
is a valid edit; exports preserve the resulting all-zero mask.

## Exports and audit trail

The browser export includes:

- `masks_corrected.tif`: uint32, T,C,Y,X, all source frames and mask layers.
- `manifest.json`: source identity, dimensions, timestamps, calibration, saved
  revision references and the TIFF checksum.
- `edit_history.json`: saved revision metadata without compressed mask blobs.
- `correction_log.csv` and `correction_log.json`: saved actions and review information.

The exporter reads a consistent database snapshot and checks every written plane.
Later saves appear in a later export. Exports do not replace earlier exports or
original inputs. CSV values that could be interpreted as spreadsheet formulas are
escaped; JSON retains their original text. The logs describe saved actions and
pixel changes, not the biological validity of an annotation.

For paired training images, use `export_training`. It exports the image channel
mapped to the selected mask layer. Review exported examples before training;
train/test splitting, sampling bias and model settings are outside this editor.

## Local operation

The server binds to 127.0.0.1, validates the local Host/Origin, and requires a
session token for writes. It is intended for a single user's workstation, not a
shared public service. Do not expose it through a public tunnel. Running a
notebook remotely does not move the data or native napari window to your laptop.
