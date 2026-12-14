from pathlib import Path
import tomllib
metadata = tomllib.loads((Path(__file__).resolve().parent / "pyproject.toml").read_text())["project"]
project = "Atraxis"
version = release = metadata["version"]
extensions = ["myst_parser"]
source_suffix = {".rst": "restructuredtext", ".md": "markdown"}
master_doc = "index"
language = "en"
exclude_patterns = ["docs/_build", "docs/index.rst", "**/AGENTS.md"]
html_theme = "alabaster"
myst_heading_anchors = 4
include_patterns = ["index.rst", "docs/**", "docs-core.md", "docs-runtime.md", "ROADMAP.md"]

# Keep user and contributor navigation separate.
templates_path = ['_templates']
html_context = {'contributor_index': 'docs/contributors', 'contributor_pages':
    ['docs/contributors', 'docs/contributing', 'docs/authentication-development', 'docs/installation-core', 'docs/docker-publication', 'docs/v1-delivery', 'docs/read-only-adapters',
     'docs/prometheus-acceptance', 'docs/source-correspondence', 'docs/certlord-correspondence',
     'docs/observation-capacity',
     'docs/release-stable', 'docs/releases/1.0.0', 'docs/releases/1.0.1', 'docs/releases/1.0.2', 'docs/releases/1.0.3', 'docs/releases/1.0.4', 'docs/releases/1.0.5', 'docs/releases/1.0.6', 'docs/releases/1.0.7', 'docs/releases/1.0.8', 'docs/releases/1.0.9', 'docs/releases/1.0.10', 'docs/releases/1.0.12rc1', 'docs/releases/1.1.0rc1', 'docs/releases/1.1.0rc2', 'docs/releases/1.0.11', 'docs/releases/1.0.11rc1', 'docs/release-process', 'docs/release-candidate', 'docs/releases/1.0.0rc1', 'docs-core', 'ROADMAP']}
html_sidebars = {'**': ['about.html', 'documentation-tracks.html', 'localtoc.html', 'searchbox.html']}
