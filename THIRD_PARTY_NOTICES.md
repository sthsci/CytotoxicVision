# Source and attribution

The editor was adapted from the author's `Imaging_Analysis` module in the
Orca/Barracuda research project. The editing engine, cache, display functions,
interaction handlers, review journal and regression tests were copied into this
repository on 21 December 2026. Their development continues here independently.
No research images, annotations, model weights, result folders or credentials
are included.

The imported project code carries the MIT license, copyright (c) 2025 Elephes
Sung. The original CytotoxicVision authors and license remain in [LICENSE](LICENSE).

Earlier editor comments credit CBX1 and rerio/zebrafish development work for
interaction and display ideas. The copied source history is recorded in
`docs/editor-source.json`; this development snapshot does not bundle either
application or their datasets. NumPy, tifffile, and optional napari/Qt components
retain their own licenses. Installing these dependencies does not relicense them.

## NK cell tutorial movies

The application can download two supplementary movies from PLOS ONE.
The package contains no copies of the movies. Their licence is
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), separate from
the MIT software licence.

© 2015 Srinivas S. Somanchi, Kelsey J. McCulley, Anitha Somanchi,
Leo L. Chan and Dean A. Lee.
[A Novel Method for Assessment of Natural Killer Cell Cytotoxicity Using Image Cytometry](https://doi.org/10.1371/journal.pone.0141074).
PLOS ONE 10(10), e0141074.

- [Movie S1, CHP134 targets](https://doi.org/10.1371/journal.pone.0141074.s001)
- [Movie S2, K562 targets](https://doi.org/10.1371/journal.pone.0141074.s002)

The authors cropped the recordings. CytotoxicVision decodes their MP4
overlays into 8-bit OME-TIFF stacks in video order. It derives Green excess
as `max(G - max(R, B), 0)` and retains the red component for context.
The Studio preview combines them into a green overlay on a grey background.
These conversions have no physical calibration. Keep the authors, source,
licence link and description of changes with any copies or adaptations.
No endorsement by the authors or PLOS is implied.

The processing extra uses imageio-ffmpeg. Its Python wrapper and the FFmpeg
executable it supplies retain their respective licences.

## Segmentation and tracking dependencies in 3.0

CytotoxicVision calls the installed implementations of Cellpose, StarDist,
BayesianTracker, Trackpy, TrackMate and Ultrack. Their code, model weights and
transitive dependencies retain their own licences. The Python wheel and source
archive do not include pretrained weights or copies of these dependencies.
Container recipes install named upstream releases; model downloads use a separate
cache and are recorded with their checksums.

Cellpose 4.3 code uses the [BSD 3-Clause licence](https://github.com/MouseLand/cellpose/blob/main/LICENSE).
The [official Cellpose checkpoint repository](https://huggingface.co/mouseland/cellpose-sam)
also declares BSD 3-Clause. CPDINO uses DINOv3 architecture code, which has the
separate [DINOv3 Licence](https://github.com/facebookresearch/dinov3/blob/6876159a11b4df116f30f667f8c9888617df0751/LICENSE.md).
The container recipes pin DINOv3 to commit
`6876159a11b4df116f30f667f8c9888617df0751` and retain its licence notice. The
CytotoxicVision MIT licence does not replace those terms.

The optional headless TrackMate adapter invokes the upstream Java implementation;
it does not implement a replacement tracking algorithm. TrackMate 7.14.0 and its
source are available from [TrackMate's release repository](https://github.com/trackmate-sc/TrackMate).
Fiji installations and Maven-resolved libraries carry their respective notices.
See [the methods guide](docs/source/methods.rst) for scientific citations.

Linux ARM64 container builds compile BayesianTracker's native library from
[upstream commit a3bd947915efe6837936f9db6db88417f0b51b45](https://github.com/quantumjot/btrack/tree/a3bd947915efe6837936f9db6db88417f0b51b45)
because the tested ARM64 wheel did not contain that library. The build removes
the x86-only `-m64` flag and otherwise uses the upstream Makefile. It uses Eigen
3.3.9, commit `0fd6b4f71dd85b2009ee4d1aeb296e2c11fc9d68`. Eigen's MPL 2.0 notice
and the native dependency licences are retained under
`/usr/share/licenses/btrack/native` in the image.


## PyVista scene exports

The optional renderer uses PyVista, VTK, trame-pyvista, trame-vtk, Trame and
nest-asyncio2. The Python distribution declares these as dependencies; it does
not vendor their implementations. The full container retains the licence files
installed by their wheels. Generated interactive HTML includes the upstream
VTK viewer JavaScript with CytotoxicVision captions and scene data.

The scene examples in the documentation use generated masks and contact-review
fixtures. The Maté Biró imaging assessment links the original publications and
movies; no figures, movie files or experimental images from those publications
are bundled with this release.
