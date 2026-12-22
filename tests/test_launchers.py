import importlib
from unittest.mock import Mock

import pytest

from cytotoxicvision import create_demo, launch_desktop
from cytotoxicvision import napari_plugin

launch_module = importlib.import_module('cytotoxicvision.launch')


def test_desktop_requires_valid_project_and_optional_renderer(tmp_path, monkeypatch):
    spawn = Mock()
    monkeypatch.setattr(launch_module.subprocess, 'Popen', spawn)
    with pytest.raises((FileNotFoundError, ValueError)):
        launch_desktop(tmp_path / 'missing')
    project = create_demo(tmp_path / 'demo')
    monkeypatch.setattr(launch_module.importlib.util, 'find_spec', lambda name: None)
    with pytest.raises(ImportError, match='desktop'):
        launch_desktop(project)
    spawn.assert_not_called()


def test_desktop_uses_same_python_and_preserves_paths_with_spaces(tmp_path, monkeypatch):
    project = create_demo(tmp_path / 'a project')
    spawn = Mock()
    monkeypatch.setattr(launch_module.subprocess, 'Popen', spawn)
    monkeypatch.setattr(launch_module.importlib.util, 'find_spec', lambda name: object())
    assert launch_desktop(project) is spawn.return_value
    spawn.assert_called_once()
    args, options = spawn.call_args
    assert args == ([launch_module.sys.executable, '-m', 'cytotoxicvision', 'desktop', str(project.resolve())],)
    assert options['start_new_session']
    assert options['stdin'] == launch_module.subprocess.DEVNULL
    assert options['stderr'] == launch_module.subprocess.STDOUT
    assert options['stdout'].name == str(project.resolve() / 'review' / 'desktop.log')
    assert (project / 'review' / 'desktop.log').is_file()


def test_napari_reuses_live_editor_and_reopens_closed_editor(tmp_path, monkeypatch):
    project = create_demo(tmp_path / 'demo')
    process = Mock()
    process.poll.return_value = None
    launch = Mock(return_value=process)
    monkeypatch.setattr(napari_plugin, 'launch_desktop', launch)
    monkeypatch.setattr(napari_plugin, '_editors', {})
    with pytest.raises(ValueError, match='project.json'):
        napari_plugin.launch_editor(project / 'images.npy')
    launch.assert_not_called()
    napari_plugin.launch_editor(project / 'project.json')
    assert 'already open' in napari_plugin.launch_editor(project / 'project.json')
    launch.assert_called_once_with(project.resolve())
    process.poll.return_value = 0
    napari_plugin.launch_editor(project / 'project.json')
    assert launch.call_count == 2
