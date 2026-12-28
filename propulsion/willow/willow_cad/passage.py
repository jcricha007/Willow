"""Describe an axisymmetric flow passage in SI units. Meshing belongs to WHISPER."""
from .performance import write_report


def passage(fixture):
    if not fixture.parameters:
        raise ValueError("Choose a parametric EDF.")
    d = fixture.layout()
    segments = list(fixture.installation.sections(d))
    points = []
    for start, end, a, b, _ in segments:
        if end > start:
            points.append((end, b))
    # Use the model's 16 mm inlet segment and nominal hub span.
    points.extend([(d.length, d.lip_r-d.p.lip_round_um/1000),
                   (d.length-16, d.bore), (d.hub_rear, d.bore), (0, d.bore)])
    for start, end, a, b, _ in segments:
        if end < start:
            points.append((end, b))
    if any(r <= d.hub for z,r in points) or any(a[0] <= b[0] for a,b in zip(points,points[1:])):
        raise ValueError("The constant hub model requires positive annular gaps and ordered sections.")
    return dict(schema="willow-annulus-1", revision=fixture.revision, hub_m=d.hub/1000,
                blade_count=d.p.blade_count, tip_m=d.rotor_r/1000,
                rotor_z_m=[d.hub_rear/1000, (d.length-16)/1000],
                stations_m=[[z/1000,r/1000] for z,r in points],
                assumption="Constant hub, conical passage segments, no individual blades or stators.")


def export_passage(editor):
    from tkinter import filedialog, messagebox
    path = filedialog.asksaveasfilename(parent=editor.root, title="New WHISPER annulus",
                                       initialfile="passage.json", defaultextension=".json")
    if path:
        try:
            write_report(path, passage(editor.state.fixture))
            editor.message.set(f"Saved WHISPER annular passage in {path}")
        except (OSError, ValueError) as exc:
            messagebox.showerror("WHISPER passage", str(exc), parent=editor.root)
