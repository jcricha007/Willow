"""Native editor lifecycle for an engineering workbench control pipe."""
import json
import os
from pathlib import Path
from queue import Empty, Queue
import stat
import sys
from threading import Thread
from time import monotonic

from . import _unique_keys
from .hardware import bounded
from .workspace import Workspace, LIMIT, digest, write_new


def read_input(folder, expected):
    path = folder / "input.willow"
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("The input must be a local regular workspace.")
    raw = bounded(path, LIMIT)
    if digest(raw) != expected:
        raise ValueError("The input changed during transfer.")
    return Workspace.decode(raw), raw


class Session:
    def __init__(self, root, folder):
        self.root = root
        self.folder = folder
        self.number = 0
        self.editor = self.pending = self.accepted = self.observed = None
        self.save = self.close = self.frozen = False
        self.changed = 0.

    def intent(self, action):
        if action == "save":
            self.save = True
        elif action == "close":
            self.close = True
        return "break"

    def open(self, request):
        from .desktop import FixtureEditor
        from .editor_state import EditorState
        name = request["name"]
        if not isinstance(name, str) or not name.isprintable():
            raise ValueError("Expected a document name.")
        expected = request.get("sha256")
        workspace, raw = read_input(self.folder, expected) if expected is not None else (None, None)
        root = self.root
        root.geometry("1190x735")
        root.minsize(900, 570)
        root.title(f"WILLOW  /  {name}  /  VALINOR")
        editor = self.editor = FixtureEditor(root, EditorState(workspace.design if workspace else None),
                                             hosted=True, project_action=self.intent)
        if workspace:
            editor.library = workspace.library
            editor.saved_library = editor.library.payload
            self.accepted = self.observed = self.identity()
        # The host owns document selection. JSON and workspace exports stay available.
        for key in ("<Control-n>", "<Control-o>"):
            root.bind(key, lambda event: "break")
        for i in (0, 1):
            editor.file_menu.entryconfigure(i, state="disabled")
        editor.file_menu.entryconfigure(2, label="Save in VALINOR")
        root.protocol("WM_DELETE_WINDOW", lambda: self.intent("close"))
        root.deiconify()
        return {"summary": workspace.summary(raw)} if workspace else {}

    def identity(self):
        return self.editor.state.fixture.revision, self.editor.library.payload

    def acknowledge(self, sha):
        if not self.pending or self.pending[0] != sha:
            raise ValueError("Unrecognized WILLOW acknowledgement.")
        _, self.accepted = self.pending
        self.pending = None
        self.editor.suite_revision, self.editor.saved_library = self.accepted
        self.editor.message.set("Synchronized with the VALINOR working copy.")
        return {}

    def handle(self, request):
        if type(request.get("id")) is not int or request["id"] != self.number + 1:
            raise ValueError("Expected the next sequential request ID.")
        self.number += 1
        action = request["action"]
        if action == "open" and self.number == 1:
            return self.open(request)
        editor = self.editor
        if not editor:
            raise ValueError("Open a document first.")
        if action == "ack":
            return self.acknowledge(request.get("sha256"))
        if action == "focus":
            if not self.frozen:
                self.root.deiconify()
                self.root.lift()
            return {}
        if self.pending:
            raise ValueError("Acknowledge the previous workspace first.")
        if action == "quit" and self.frozen:
            return {"quit": True}
        if action == "resume" and self.frozen:
            self.frozen = self.close = False
            self.root.deiconify()
            return {}
        if self.frozen or action not in ("poll", "sync", "freeze"):
            raise ValueError("Unsupported request in the current editor state.")
        busy = self.root.grab_current() or editor.native_job is not None
        if busy and action != "poll":
            raise ValueError("Finish the WILLOW dialog or SolidWorks export first.")
        state = self.identity()
        draft = editor._has_draft()
        if state != self.observed:
            self.observed, self.changed = state, monotonic()
        dirty = draft or state != self.accepted
        result = dict(save=self.save, close=self.close, dirty=dirty)
        if busy or (action == "poll" and not (self.save or self.close)
                    and (draft or monotonic() - self.changed < 1.0)):
            return result
        if draft and not editor.apply():
            raise ValueError("Resolve the WILLOW draft before saving. " + editor.message.get())
        state = self.identity()
        if state != self.accepted:
            workspace = Workspace(editor.state.fixture, editor.library)
            raw = workspace.encode()
            summary = workspace.summary(raw)
            write_new(self.folder / f"update-{self.number}.willow", raw)
            self.pending = summary["sha256"], state
            result["summary"] = summary
        if action == "freeze":
            self.root.withdraw()
            self.frozen = True
        self.save = False
        return result

    def disconnected(self):
        app = self.editor
        if app is None or (not self.pending and self.accepted == self.identity()
                           and not app._has_draft() and app.native_job is None):
            self.root.destroy()
            return
        self.root.deiconify()
        self.root.protocol("WM_DELETE_WINDOW", app.close)
        app.project_action = lambda _: app.export_workspace()
        app.file_menu.entryconfigure(2, label="Export recovery copy…")
        app.message.set("VALINOR disconnected. Export a workspace copy before closing.")


def run():
    # Reserve stdout for one control response per request. Redirect native CAD diagnostics.
    channel = os.fdopen(os.dup(sys.stdout.fileno()), "wb", buffering=0)
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    import tkinter as tk
    from .cad import backend
    # On Windows the BLAS loader can block behind a worker reading stdin.
    # Complete native imports and the renderer's first compilation before that read.
    from . import desktop, software_viewport
    backend()
    if not callable(desktop.run) or not callable(software_viewport.render):
        raise RuntimeError("Missing desktop renderer.")
    root = tk.Tk()
    root.withdraw()
    session = Session(root, Path.cwd())
    queue = Queue(maxsize=2)

    def receive():
        try:
            while True:
                line = sys.stdin.buffer.readline(16385)
                if len(line) > 16384 or not line.endswith(b"\n"):
                    break
                queue.put(line)
        finally:
            queue.put(None)

    def dispatch():
        try:
            line = queue.get_nowait()
        except Empty:
            root.after(30, dispatch)
            return
        if line is None:
            session.disconnected()
            return
        request_id = session.number + 1
        try:
            request = json.loads(line.decode("utf-8"), object_pairs_hook=_unique_keys)
            if type(request) is not dict:
                raise ValueError("Invalid command.")
            if type(request.get("id")) is int:
                request_id = request["id"]
            reply = session.handle(request)
        except Exception as exc:
            reply = {"error": str(exc)[:400] or type(exc).__name__}
        try:
            channel.write(json.dumps(dict(id=request_id, **reply), allow_nan=False).encode() + b"\n")
        except OSError:
            session.disconnected()
            return
        if reply.get("quit"):
            root.destroy()
        else:
            root.after(30, dispatch)

    Thread(target=receive, daemon=True).start()
    root.after(1, dispatch)
    root.mainloop()
