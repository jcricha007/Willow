"""Exercise a staged Windows package with a real Tk editor and portable project files."""
from hashlib import sha256
import json
from pathlib import Path
from subprocess import run, Popen, PIPE
import sys
from tempfile import TemporaryDirectory
from threading import Timer


def native(root, folder, initial=None):
    script = root / "linked.py"
    python = json.loads((root / "python.json").read_text())["Path"]
    if initial is not None:
        (folder / "input.willow").write_bytes(initial)
    with (folder / "editor.log").open("wb") as log, Popen(
            [python, "-I", "-B", "-u", script, "--workbench"], cwd=folder, stdin=PIPE,
            stdout=PIPE, stderr=log) as proc:
        timer = Timer(150, proc.kill)
        timer.start()
        index = 0

        def send(action, **data):
            nonlocal index
            index += 1
            proc.stdin.write(json.dumps(dict(id=index, action=action, name="Test EDF", **data)).encode()+b"\n")
            proc.stdin.flush()
            line = proc.stdout.readline(16385)
            assert 0 < len(line) <= 16384, line[:150]
            reply = json.loads(line)
            assert reply["id"] == index and "error" not in reply, reply
            return reply

        try:
            opened = send("open", sha256=sha256(initial).hexdigest() if initial else None)
            sync = send("sync")
            if initial is None:
                data = (folder / "update-2.willow").read_bytes()
                summary = sync["summary"]
                assert sync["dirty"] and summary["sha256"] == sha256(data).hexdigest()
                send("ack", sha256=summary["sha256"])
            else:
                data, summary = initial, opened["summary"]
                assert summary["sha256"] == sha256(data).hexdigest()
                assert not sync["dirty"] and "summary" not in sync
            assert summary["rotor_mm"] == 90.2 and summary["blades"] == 12
            assert not send("poll")["dirty"]
            send("focus")
            send("freeze")
            send("resume")
            send("freeze")
            assert send("quit")["quit"]
            proc.stdin.close()
            assert proc.wait(timeout=30) == 0
            return data
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()


def check(root):
    bridge = root / "WillowBridge.exe"
    sys.path.insert(0, str(root))
    from willow_cad.workspace import Workspace
    from dataclasses import replace
    with TemporaryDirectory(prefix="Willow check ") as temp:
        folder = Path(temp)
        def call(*args, reject=False):
            r = run([bridge, *args], cwd=folder, capture_output=True, timeout=100)
            if reject:
                assert r.returncode == 2, r
            else:
                assert r.returncode == 0, r.stderr
                return json.loads(r.stdout) if r.stdout else None

        baseline = native(root, folder)
        (folder / "A.willow").write_bytes(baseline)
        w = Workspace.decode(baseline)
        rev = replace(w, design=replace(w.design, label="Test EDF B"),
                      library=w.library.add("Battery", dict(kind="battery", cells=6, mah=1000, c_rate=20)))
        rev.save(folder / "B.willow")
        a = call("create", "A.willow", "one.valinor")
        assert call("list", "one.valinor") == a
        doc = a["documents"][0]["id"]
        call("create", "B.willow", "one.valinor", reject=True)
        call("revise", "one.valinor", "stale", doc, "B.willow", "stale.valinor", reject=True)
        assert not (folder / "stale.valinor").exists()
        b = call("revise", "one.valinor", a["token"], doc, "B.willow", "two.valinor")
        assert a["id"] == b["id"] and b["documents"][0]["sequence"] == 2
        assert call("list", "one.valinor") == a
        call("extract", "two.valinor", doc, "old.willow", b["history"][0]["id"])
        assert (folder / "old.willow").read_bytes() == baseline
        call("extract", "two.valinor", doc, "new.willow")
        saved = (folder / "new.willow").read_bytes()
        assert saved == rev.encode()
        native(root, folder, saved)
        c = call("add", "two.valinor", b["token"], "A.willow", "three.valinor")
        assert len(c["documents"]) == 2 and c["history"] == b["history"]
        (folder / "bad.willow").write_bytes(saved[:-4])
        call("create", "bad.willow", "bad.valinor", reject=True)
        assert not (folder / "bad.valinor").exists()
        print("Two native editor sessions, portable revisions, history, extraction and refusal checks passed.")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve())
