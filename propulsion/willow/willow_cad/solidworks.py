"""Direct export to a running Windows SOLIDWORKS instance. No STEP handoff."""

from contextlib import contextmanager
import json
from math import isfinite
import os
from pathlib import Path
from uuid import uuid4

from .native_features import plan
from .sw_features import PartWriter, array, invoke


_IDENTITY = (1., 0., 0., 0., 1., 0., 0., 0., 1., 0., 0., 0., 1., 0., 0., 0.)


def _connect():
    import pythoncom
    from win32com.client.dynamic import Dispatch
    try:
        active = pythoncom.GetActiveObject("SldWorks.Application")
        return Dispatch(active.QueryInterface(pythoncom.IID_IDispatch))
    except pythoncom.com_error as exc:
        raise RuntimeError(
            "Cannot connect to SolidWorks. Open it, finish signing in and dismiss any startup dialogs. "
            "Run WILLOW and SolidWorks as the same Windows user at the same privilege level, then retry. "
            f"COM 0x{exc.hresult & 0xffffffff:08X}."
        ) from exc


@contextmanager
def _session():
    if os.name != "nt":
        raise RuntimeError("Direct SolidWorks export requires Windows. Export STEP is still available.")
    try:
        import pythoncom
        import win32com.client
    except ImportError as exc:
        raise RuntimeError("Install the WILLOW CAD requirements including pywin32 in this Python runtime.") from exc
    pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
    try:
        yield _connect()
    finally:
        pythoncom.CoUninitialize()


def _template(app, kind):
    suffix, label = (".prtdot", "part") if kind == 1 else (".asmdot", "assembly")
    path = invoke(app, "GetUserPreferenceStringValue", 7+kind)
    if not path or not Path(path).is_file():
        path = invoke(app, "GetDocumentTemplate", kind, "", 0, 0., 0.)
    if not path or Path(path).suffix.lower() != suffix or not Path(path).is_file():
        raise RuntimeError(f"Set a local default {label} template in SolidWorks System Options > Default Templates.")
    return path


def _active(app, doc):
    active = app.ActiveDoc
    title = invoke(doc, "GetTitle")
    if (active is None or not title or invoke(active, "GetTitle") != title
            or invoke(active, "GetPathName") != invoke(doc, "GetPathName")):
        raise RuntimeError("The active SolidWorks document changed. Export stopped to protect your open work.")
    return title


def _new(app, template, kind):
    before = invoke(app, "GetDocumentCount")
    doc = invoke(app, "NewDocument", template, 0, 0., 0.)
    if (doc is None or invoke(app, "GetDocumentCount") != before + 1
            or invoke(doc, "GetType") != kind or invoke(doc, "GetPathName")):
        raise RuntimeError("SolidWorks did not create a new, unsaved document of the requested type.")
    _active(app, doc)
    invoke(doc, "SetUnits", 0, 0, 1, 3, False)
    if invoke(doc, "GetUnits")[0] != 0:
        raise RuntimeError("The new document did not retain millimeter units.")
    if kind == 1 and (invoke(doc, "GetBodies2", 0, False) or invoke(doc, "GetBodies2", 1, False)):
        raise RuntimeError("Choose an empty part template.")
    if kind == 2 and invoke(doc, "GetComponentCount", True) != 0:
        raise RuntimeError("Choose an empty assembly template.")
    return doc


def _save_new(app, doc, path, *, close=False):
    _active(app, doc)
    if invoke(doc, "GetPathName") or os.path.lexists(path):
        raise FileExistsError(f"Refusing to replace {path}.")
    invoke(doc, "ClearSelection2", True)
    invoke(doc, "ShowNamedView2", "", 7)  # Isometric
    invoke(doc, "ViewZoomtofit2")
    code = invoke(doc, "SaveAs3", str(path), 0, 1)  # Current version, silent
    if (type(code) is not int or code != 0 or not path.is_file() or path.stat().st_size == 0
            or Path(invoke(doc, "GetPathName")) != path):
        raise RuntimeError(f"SolidWorks could not verify the saved file {path.name} (save code {code}).")
    if close:
        title = _active(app, doc)
        if invoke(doc, "GetSaveFlag") or Path(title).stem.casefold() != path.stem.casefold():
            raise RuntimeError(f"Leaving {path.name} open because its title or saved state changed.")
        # Close only the just-saved, uniquely named WILLOW part. AddComponents3
        # loads the saved files by path so seven idle part windows are unnecessary.
        before = invoke(app, "GetDocumentCount")
        invoke(app, "CloseDoc", title)
        if invoke(app, "GetDocumentCount") != before-1:
            raise RuntimeError(f"Could not confirm closure of {path.name}.")


def _check_components(doc, paths, *, fixed):
    components = tuple(invoke(doc, "GetComponents", True) or ())
    actual = [Path(invoke(item, "GetPathName")) for item in components]
    if len(components) != len(paths) or set(actual) != set(paths):
        raise RuntimeError("SolidWorks did not resolve all eight generated part paths.")
    for component, path in zip(components, actual):
        transform = tuple(component.Transform2.ArrayData)
        if (len(transform) != 16 or any(not isfinite(v) or abs(v-e) > 1e-8
                                         for v, e in zip(transform[:13], _IDENTITY[:13]))):
            raise RuntimeError(f"{path.name} moved away from the assembly datum.")
        if fixed and not invoke(component, "IsFixed"):
            raise RuntimeError(f"{path.name} is no longer fixed at the assembly origin.")
    return components


def _insert_parts(doc, paths):
    invoke(doc, "AddComponents3", array(map(str, paths), strings=True), array(_IDENTITY*len(paths)),
           array([""]*len(paths), strings=True))
    for part in _check_components(doc, paths, fixed=False):
        if not invoke(part, "IsFixed"):
            import pythoncom
            from win32com.client import VARIANT
            invoke(doc, "ClearSelection2", True)
            if not invoke(part, "Select4", False, VARIANT(pythoncom.VT_DISPATCH, None), False):
                raise RuntimeError("SolidWorks could not select a component for fixing.")
            invoke(doc, "FixComponent")
    invoke(doc, "ClearSelection2", True)
    if not invoke(doc, "ForceRebuild3", False):
        raise RuntimeError("SolidWorks could not rebuild the native assembly.")
    _check_components(doc, paths, fixed=True)


def _write(app, parent, fixture, parts, volumes, progress):
    part_template, assembly_template = _template(app, 1), _template(app, 2)
    tag = uuid4().hex[:10]
    stem = f"{fixture.file_stem()[:40]}-SW-{tag}"
    folder = parent / stem
    target = folder / f"{stem}.SLDASM"
    paths = [folder / f"{part.name}-{tag}.SLDPRT" for part in parts]
    if max(len(str(p)) for p in [*paths, target]) > 250:
        raise ValueError("Choose a shorter destination path for the SolidWorks files.")
    folder.mkdir(exist_ok=False)
    (folder / "design.json").write_bytes(fixture.to_bytes())
    results = {}
    stage = "Starting SolidWorks export"
    with (folder / "export.log").open("x", encoding="utf-8", buffering=1) as log:
        def note(message):
            nonlocal stage
            stage = message
            print(message, file=log)
            progress(message)

        try:
            for index, (part, path, expected) in enumerate(zip(parts, paths, volumes, strict=True), 1):
                note(f"Part {index}/{len(parts)} · {part.name}")
                doc = _new(app, part_template, 1)
                writer = PartWriter(doc)

                def advance(message):
                    _active(app, doc)
                    note(message)

                volume = writer.build(part, expected, advance)
                note(f"Saving {part.name}")
                _save_new(app, doc, path, close=True)
                results[part.name] = dict(file=path.name, features=writer.names,
                                          reference_mm3=expected, native_mm3=volume)
            note("Assembling eight components at the common datum")
            doc = _new(app, assembly_template, 2)
            _insert_parts(doc, paths)
            note("Saving native assembly")
            _save_new(app, doc, target)
            _check_components(doc, paths, fixed=True)
            report = dict(revision=fixture.revision, assembly=target.name, parts=results,
                          solidworks=invoke(app, "RevisionNumber"))
            (folder / "verified.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
            note(f"Opened {target.name}")
        except Exception as exc:
            print(f"Stopped: {exc}", file=log)
            raise RuntimeError(f"SolidWorks stopped at {stage}. {exc}\nPartial export in {folder}") from exc
    return target


def export_native(assembly, parent, progress=lambda text: None):
    """Create a fresh package and leave its verified assembly open in SolidWorks."""
    parent = Path(parent).resolve(strict=True)
    if not parent.is_dir():
        raise ValueError("Choose an existing parent folder for the SolidWorks export.")
    if assembly.fixture.parameters is None:
        raise ValueError("Use a parametric EDF. Enable component parameters or start a new design.")
    from .parameters import has_profile
    if assembly.fixture.installation.names():
        raise ValueError("Use STEP for an assembly with equipment or ducts.")
    if has_profile(assembly.fixture.parameters):
        raise ValueError("Use STEP for custom profiles. Native replay supports the original profile only.")
    progress("Connecting to SolidWorks")
    try:
        with _session() as app:
            progress("Preparing native feature profiles")
            parts = plan(assembly.fixture)
            if tuple(p.name for p in parts) != assembly.part_ids:
                raise ValueError("The native parts do not match the current assembly.")
            volumes = tuple(shape.Volume() for shape in assembly.shapes)
            return _write(app, parent, assembly.fixture, parts, volumes, progress)
    except (ValueError, RuntimeError, OSError):
        raise
    except Exception as exc:
        raise RuntimeError(f"SolidWorks automation failed. {exc}") from exc
