import os

import pytest

from portwatch import vscode
from portwatch.system import HOME, IS_WIN


def test_editor_and_extension_processes_are_internal():
    assert vscode.is_internal({"name": "Code.exe"})
    assert vscode.is_internal({"name": "node", "cmdline": ["node", "/h/.vscode/extensions/a/s.js"]})
    assert not vscode.is_internal({"name": "node", "cmdline": ["node", "server.js"]})


def test_uri_to_path():
    uri = "file:///c%3A/Code/mio%20progetto" if IS_WIN else "file:///home/io/mio%20progetto"
    expected = "c:\\Code\\mio progetto" if IS_WIN else "/home/io/mio progetto"
    assert vscode.uri_to_path(uri) == expected
    assert vscode.uri_to_path("vscode-remote://x") is None
    assert vscode.uri_to_path(None) is None


def test_project_root_climbs_to_marker(tmp_path):
    (tmp_path / "pyproject.toml").touch()
    deep = tmp_path / "src" / "pkg"
    deep.mkdir(parents=True)
    assert vscode.project_root(str(deep), set()) == str(tmp_path)


def test_folder_without_markers_is_its_own_project(tmp_path):
    assert vscode.project_root(str(tmp_path), set()) == str(tmp_path)


def test_monorepo_opened_in_editor_wins(tmp_path):
    (tmp_path / ".git").mkdir()
    child = tmp_path / "web"
    child.mkdir()
    (child / "package.json").touch()
    assert vscode.project_root(str(child), set()) == str(child)
    assert vscode.project_root(str(child), {str(tmp_path)}) == str(tmp_path)


@pytest.mark.parametrize("cwd", [None, HOME, os.path.abspath(os.sep)])
def test_home_and_root_are_not_projects(cwd):
    assert vscode.project_root(cwd, set()) is None
