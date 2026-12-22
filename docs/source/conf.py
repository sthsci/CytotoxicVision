"""Build with python -m sphinx -W -b html docs/source build/site."""
from cytotoxicvision import __version__

project = 'CytotoxicVision'
author = 'Elephes Sung and contributors'
release = __version__
extensions = ['sphinx.ext.autodoc', 'sphinx.ext.napoleon', 'sphinx.ext.mathjax', 'sphinx.ext.viewcode']
autodoc_member_order = 'bysource'
autodoc_typehints = 'description'
html_theme = 'pydata_sphinx_theme'
html_static_path = ['_static']
html_sidebars = {page: [] for page in ('demo', 'docker', 'studio', 'editor', 'import', 'checks', 'reproducibility')}
html_title = f'{project} {release}'
html_logo = '../../src/cytotoxicvision/icon.png'
html_favicon = html_logo
html_context = {'github_user': 'sthsci', 'github_repo': 'CytotoxicVision', 'github_version': 'main', 'doc_path': 'docs/source'}
