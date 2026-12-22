# CytotoxicVision artwork

The official logo is [B2 peach](b2/b2-01-peach.png). Its 1024 × 1024 PNG retains
the original colours, proportions and transparent rounded corners.

`src/cytotoxicvision/icon.png` is an exact copy for installation with the Python
package. The root README and desktop application both use that packaged copy.
To refresh it from the official artwork, run from the repository root:

```bash
cp docs/images/brand/b2/b2-01-peach.png src/cytotoxicvision/icon.png
```

The other B2 colours, earlier SVG designs and comparison sheets remain design
alternatives. `previous-icon.png` preserves the former application icon. The
application uses the official peach design consistently; no runtime icon
selector is needed.

Qt loads the packaged PNG by an absolute path beside `desktop.py` and sets the
application icon before creating the editor window. This provides the default
window icon and uses Qt's macOS application-icon support. Qt scales the original
image for each display density. No changes to Python, PyCharm, napari or Jupyter
application bundles are required.

There is currently no CytotoxicVision `.app` bundling workflow or icon resource
to update. A future native bundle will also need its own launcher icon metadata.
