"""Build with python -m sphinx -W -b html docs/source build/site."""
from cytotoxicvision import __version__

project = 'CytotoxicVision'
author = 'Elephes Sung and contributors'
release = __version__
extensions = ['sphinx.ext.autodoc', 'sphinx.ext.napoleon', 'sphinx.ext.mathjax', 'sphinx.ext.viewcode']
autodoc_member_order = 'bysource'
autodoc_typehints = 'description'
html_theme = 'pydata_sphinx_theme'
html_title = f'{project} {release}'
html_logo = '../../src/cytotoxicvision/icon.png'
html_favicon = html_logo
html_context = {'github_user': 'sthsci', 'github_repo': 'CytotoxicVision', 'github_version': 'main', 'doc_path': 'docs/source'}


def include_examples(app, docname, source):
    from pathlib import Path
    if docname == "studio" and (Path(app.srcdir) / "screens/studio-preview.png").exists():
        source[0] += "\n\nScreenshots of the synthetic workflow\n-------------------------------------\n"
        for name, description in (
            ("catalogue", "Three fields grouped by donor and condition."),
            ("illumination", "Estimated illumination correction and the original field."),
            ("preview", "Raw pixels, normalised input and watershed contours."),
            ("editor", "The original mask editor with the selected field open."),
            ("quality", "Initial mask measurements for a time series."),
            ("dataset", "Three approved frames assigned to independent groups."),
        ):
            source[0] += f"\n.. figure:: screens/studio-{name}.png\n   :alt: {description}\n\n   {description}\n"


def setup(app):
    app.connect("source-read", include_examples)
