"""Software display must preserve depth, picking and CAD inspection controls."""
from math import pi

import pytest


def test_software_view_depth_section_and_picking(monkeypatch):
    pytest.importorskip('numba')
    pytest.importorskip('vtkmodules')
    from willow_cad.viewport import Viewport
    from willow_cad.inspection import View
    from willow_cad.branding import DARK

    monkeypatch.setenv("WILLOW_RENDERER", "software")
    viewport = Viewport()
    try:
        preview = tuple((name, ((-1, -1, z), (1, -1, z), (0, 1, z)), ((0, 1, 2),))
                        for name, z in [('Front', 1), ('Rear', -1)])

        def draw(**kwargs):
            return viewport.rgb(preview, 120, 120, 0., pi/2, 1., **kwargs)

        image = draw()
        assert image.shape == (120, 120, 3)
        assert (image[60, 60] != image[0, 0]).any()
        assert viewport.pick(60, 60) == 'Front'
        assert viewport.pick(0, 0) is None
        assert viewport.pick(-1, 0) is None
        draw(inspection=View(axis="Z", reverse=True))
        assert viewport.pick(60, 60) == 'Rear'
        draw(inspection=View(hidden=('Front',)))
        assert viewport.pick(60, 60) == 'Rear'
        viewport.set_theme(DARK)
        dark = draw(selected=('Rear',), isolate=True)
        assert (image[0, 0] != dark[0, 0]).any()
        assert viewport.pick(60, 60) == 'Rear'
        draw(wire=True)
        assert viewport.pick(60, 60) is None
        assert (viewport.owners >= 0).any()
    finally:
        viewport.close()
