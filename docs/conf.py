"""Configuration file for the Sphinx documentation builder.

Full list of options can be found in the Sphinx documentation:
https://www.sphinx-doc.org/en/master/usage/configuration.html
"""

import sys
from pathlib import Path

docs_dir = Path(__file__).parent
project_root = docs_dir.parent
sys.path.insert(0, str(project_root / "src"))

# -- Project information

project = 'mava-exchange'
copyright = '2026, SDSC'
author = 'Sabine Maennel'

# -- Configuration

extensions = [
    'sphinx.ext.autodoc',        # Extract docs from docstrings
    'sphinx.ext.autosummary',    # Generate summary tables
    'sphinx.ext.napoleon',       # Support NumPy/Google docstrings
    'sphinx.ext.intersphinx',    # Link to other docs
    'myst_parser',               # Parse Markdown
    'sphinx_design',             # Dropdowns and tabs (example manifest page)
    'sphinxcontrib.mermaid',     # Mermaid diagrams (development guide)
]

# Autosummary: tells Sphinx to auto-create detailed pages
autosummary_generate = True
autosummary_imported_members = False

# Autodoc: what to show by default
autodoc_default_options = {
    'members': True,              # Show all members
    'undoc-members': False,       # Hide undocumented stuff
    'special-members': False,     # Hide __special__ methods
    'exclude-members': '__weakref__, __dict__, __module__, __init__',
    'member-order': 'bysource',
}

# Enable Markdown features like tables and task lists
myst_enable_extensions = ["colon_fence", "html_image", "attrs_inline"]

# Links to headings within a page (#format-and-api-changes), down to level 3.
myst_heading_anchors = 3

# ```mermaid code blocks are diagrams, as on GitHub (development guide).
myst_fence_as_directive = ["mermaid"]

templates_path = ['_templates']
exclude_patterns = []

# Tell Sphinx to look for .md files
source_suffix = {
    '.rst': 'restructuredtext',
    '.md': 'markdown',
}

# Don't show module paths in TOC
toc_object_entries_show_parents = 'hide'

# -- Options for HTML output -------------------------------------------------

html_theme = 'furo'
html_title = "mava-exchange"
html_static_path = ['_static']
html_theme_options = {
    "light_logo": "assets/mava_logo.svg",
    "dark_logo": "assets/mava_logo.svg",
    "navigation_with_keys": True,
    "sidebar_hide_name": False,
}
# Copied to the site root as they are. The ontology files are published so
# that the ontology namespace can redirect RDF tools to them.
html_extra_path = [
    '.nojekyll',
    '../spec/mava.ttl',
    '../src/mava_exchange/profile/shapes.ttl',
]

html_css_files = [
    'styles.css',
]
html_additional_pages = {
    "mava-ontology": "mava.html",
    "viewer-app": "viewer.html"
}
html_favicon = '_static/assets/favicon.ico'
