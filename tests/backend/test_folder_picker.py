from unittest.mock import Mock, call

import pytest

from backend.routers import system


@pytest.mark.parametrize("selection, expected", [("C:/project", "C:/project"), ("", None)])
def test_folder_picker_focuses_parent_and_destroys_root(monkeypatch, selection, expected):
    root = Mock()
    actions = Mock()
    actions.attach_mock(root, "root")
    picker = Mock(return_value=selection)
    actions.attach_mock(picker, "picker")
    monkeypatch.setattr(system.tk, "Tk", lambda: root)
    monkeypatch.setattr(system.filedialog, "askdirectory", picker)

    assert system._pick_folder() == expected
    assert actions.mock_calls == [
        call.root.withdraw(),
        call.root.attributes("-topmost", True),
        call.root.lift(),
        call.root.focus_force(),
        call.picker(parent=root),
        call.root.destroy(),
    ]


def test_folder_picker_destroys_root_after_error(monkeypatch):
    root = Mock()
    monkeypatch.setattr(system.tk, "Tk", lambda: root)
    monkeypatch.setattr(system.filedialog, "askdirectory", Mock(side_effect=RuntimeError("picker failed")))

    with pytest.raises(RuntimeError, match="picker failed"):
        system._pick_folder()
    root.destroy.assert_called_once()