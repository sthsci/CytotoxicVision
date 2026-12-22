"""Napari launcher for the full correction editor in a separate window."""
from pathlib import Path

from .launch import launch_desktop

_editors = {}


def launch_editor(project_file: Path) -> str:
    """Select a project.json file and open its segmentation editor."""
    project_file = Path(project_file).expanduser().resolve()
    if project_file.name != 'project.json' or not project_file.is_file():
        raise ValueError('Select a CytotoxicVision project.json file')
    process = _editors.get(project_file)
    if process is not None and process.poll() is None:
        return 'The editor for this project is already open in a separate window.'
    _editors[project_file] = launch_desktop(project_file.parent)
    return 'Started the desktop editor. Save changes and close it in its own window.'
