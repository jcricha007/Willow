from dataclasses import replace
from types import SimpleNamespace as Stub
from unittest.mock import Mock

import pytest

from willow_cad import sample
from willow_cad.hardware import Library
from willow_cad.hosted import Session, read_input
from willow_cad.workspace import Workspace, digest


@pytest.fixture
def session(tmp_path):
    root = Mock()
    root.grab_current.return_value = None
    s = Session(root, tmp_path)
    s.editor = Stub(state=Stub(fixture=sample()), library=Library(), native_job=None,
                    message=Mock(), _has_draft=lambda: False)
    return s


def test_ack_matches_snapshot_even_if_new_edits_arrive(session):
    s = session
    result = s.handle(dict(id=1, action="sync"))
    raw = (s.folder / "update-1.willow").read_bytes()
    assert result["summary"]["sha256"] == digest(raw)
    assert result["summary"]["rotor_mm"] == 90.2
    assert Workspace.decode(raw).design == sample()
    s.editor.library = Library().add("ESC", dict(kind="esc", limit_a=40, max_v=24))
    with pytest.raises(ValueError):
        s.handle(dict(id=2, action="ack", sha256="0"*64))
    with pytest.raises(ValueError):
        s.handle(dict(id=3, action="freeze"))
    s.handle(dict(id=4, action="ack", sha256=digest(raw)))
    assert s.accepted != s.identity()
    assert s.handle(dict(id=5, action="poll"))["dirty"]
    s.intent("save")
    update = s.handle(dict(id=6, action="poll"))
    assert update["save"] and update["summary"]["hardware"] == {"esc": 1}
    s.handle(dict(id=7, action="ack", sha256=update["summary"]["sha256"]))
    assert s.accepted == s.identity()
    assert not s.handle(dict(id=8, action="sync"))["dirty"]


def test_stop_on_invalid_draft_and_busy_modal(session):
    s = session
    s.editor._has_draft = lambda: True
    s.editor.apply = Mock(return_value=False)
    s.editor.message.get.return_value = "Invalid edit"
    assert s.handle(dict(id=1, action="poll"))["dirty"]
    s.editor.apply.assert_not_called()
    with pytest.raises(ValueError, match="Invalid edit"):
        s.handle(dict(id=2, action="freeze"))
    s.root.grab_current.return_value = object()
    with pytest.raises(ValueError, match="dialog"):
        s.handle(dict(id=3, action="sync"))
    assert not s.frozen and not list(s.folder.iterdir())


def test_immutable_updates_and_sequence(session):
    s = session
    with pytest.raises(ValueError):
        s.handle(dict(id=2, action="sync"))
    (s.folder / "update-1.willow").write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        s.handle(dict(id=1, action="sync"))
    assert not s.pending and (s.folder / "update-1.willow").read_bytes() == b"keep"
    s.accepted = s.identity()
    s.intent("close")
    assert s.handle(dict(id=2, action="freeze"))["close"]
    s.handle(dict(id=3, action="resume"))
    assert not s.close
    s.editor.state.fixture = replace(sample(), label="Revision B")
    reply = s.handle(dict(id=4, action="freeze"))
    with pytest.raises(ValueError):
        s.handle(dict(id=5, action="quit"))
    s.handle(dict(id=6, action="ack", sha256=reply["summary"]["sha256"]))
    assert s.handle(dict(id=7, action="quit"))["quit"]


def test_reject_changed_input(tmp_path):
    w = Workspace(sample(), Library())
    w.save(tmp_path / "input.willow")
    assert read_input(tmp_path, digest(w.encode()))[0].design == w.design
    with pytest.raises(ValueError):
        read_input(tmp_path, "a"*64)


def test_real_editor_host_save_and_recovery(tmp_path):
    tk = pytest.importorskip("tkinter")
    pytest.importorskip("cadquery")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk desktop required")
    try:
        root.withdraw()
        s = Session(root, tmp_path)
        s.handle(dict(id=1, action="open", name="Powerfun"))
        root.update()
        editor = s.editor
        assert editor.file_menu.entrycget(0, "state") == "disabled"
        editor.vars["shroud_length_um"].set("83.125")
        editor.library = editor.library.add("M", dict(kind="motor", kv=1400, limit_a=25))
        editor.save()
        reply = s.handle(dict(id=2, action="poll"))
        assert reply["save"] and reply["summary"]["length_mm"] == 83.125
        restored = Workspace.read(tmp_path / "update-2.willow")
        assert restored.library.payload == editor.library.payload
        assert restored.design.shroud_length_um == 83125
        s.handle(dict(id=3, action="ack", sha256=reply["summary"]["sha256"]))
        assert not editor.dirty()
        editor.label.set("Unsynchronized revision")
        s.disconnected()
        assert root.winfo_exists() and "recovery" in editor.file_menu.entrycget(2, "label")
        assert editor.dirty()
    finally:
        root.destroy()
