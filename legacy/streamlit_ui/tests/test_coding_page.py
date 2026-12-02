from unittest.mock import MagicMock


def test_coding_page_applies_workspace_and_displays_tree(tmp_path, monkeypatch):
    import coding_manager
    from views import coding
    monkeypatch.setattr(coding, "list_installed_models", lambda: [])

    class SessionState(dict):
        __getattr__ = dict.__getitem__
        __setattr__ = dict.__setitem__

    streamlit = MagicMock()
    streamlit.session_state = SessionState()
    streamlit.text_input.return_value = str(tmp_path)
    streamlit.button.side_effect = lambda label, **kwargs: label == "+ 새 프로젝트 폴더 연결"
    streamlit.selectbox.side_effect = lambda label, options, index=0, **kwargs: options[index]
    streamlit.radio.side_effect = lambda label, options, index=0, **kwargs: options[index]
    streamlit.chat_input.return_value = None
    (tmp_path / "app.py").write_text("pass", encoding="utf-8")
    monkeypatch.setattr(coding_manager, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(coding, "st", streamlit)
    coding.render_coding_page()
    streamlit.button.return_value = False
    streamlit.button.side_effect = None
    coding.render_coding_page()
    state = coding_manager.load_coding_state()
    assert state["workspaces"][state["active_workspace_id"]]["root_path"] == str(tmp_path.resolve())
    assert "app.py" in streamlit.code.call_args.args[0]


def test_coding_page_rejects_invalid_workspace_without_replacing_current(tmp_path, monkeypatch):
    import coding_manager
    from views import coding
    monkeypatch.setattr(coding, "list_installed_models", lambda: [])

    class SessionState(dict):
        __getattr__ = dict.__getitem__
        __setattr__ = dict.__setitem__

    streamlit = MagicMock()
    streamlit.session_state = SessionState()
    streamlit.text_input.return_value = str(tmp_path / "missing")
    streamlit.button.side_effect = lambda label, **kwargs: label == "+ 새 프로젝트 폴더 연결"
    streamlit.selectbox.side_effect = lambda label, options, index=0, **kwargs: options[index]
    streamlit.radio.side_effect = lambda label, options, index=0, **kwargs: options[index]
    streamlit.chat_input.return_value = None
    monkeypatch.setattr(coding_manager, "DATA_DIR", tmp_path / "data")
    workspace = coding_manager.add_or_select_workspace(str(tmp_path))
    monkeypatch.setattr(coding, "st", streamlit)
    coding.render_coding_page()
    assert coding_manager.load_coding_state()["active_workspace_id"] == workspace["id"]
    streamlit.error.assert_called_once()


def test_coding_page_prompts_when_no_workspace(tmp_path, monkeypatch):
    import coding_manager
    from views import coding
    monkeypatch.setattr(coding, "list_installed_models", lambda: [])

    class SessionState(dict):
        __getattr__ = dict.__getitem__
        __setattr__ = dict.__setitem__

    streamlit = MagicMock()
    streamlit.session_state = SessionState()
    streamlit.text_input.return_value = ""
    streamlit.button.return_value = False
    monkeypatch.setattr(coding_manager, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(coding, "st", streamlit)
    coding.render_coding_page()
    streamlit.info.assert_called_once()
    streamlit.code.assert_not_called()