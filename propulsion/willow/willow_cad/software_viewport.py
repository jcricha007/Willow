"""CPU rendering for machines without a working OpenGL context."""
import numpy as np
from numba import njit


# Compile before the embedded window starts receiving events. Importing BLAS
# from the first redraw can block the Tk event loop on Windows.
@njit("void(float64[:,::1], int64[:,::1], float64[:,::1], int32[:,::1], "
      "uint8[:,:,::1], int64, float64, boolean)", cache=True)
def _draw(points, faces, depth, owners, pixels, part, color, wire):
    """Rasterize orthographic triangles, interpolating depth and the section plane."""
    height, width = depth.shape
    for i, j, k in faces:
        a, b, c = points[i], points[j], points[k]
        x0, y0 = a[0], a[1]
        dx, dy, dz = b[0]-x0, b[1]-y0, b[2]-a[2]
        ex, ey, ez = c[0]-x0, c[1]-y0, c[2]-a[2]
        det = dx*ey - ex*dy
        if abs(det) < 1.e-10 or max(a[3], b[3], c[3]) < 0:
            continue
        left = max(0, int(np.ceil(min(x0, b[0], c[0]))))
        right = min(width-1, int(np.floor(max(x0, b[0], c[0]))))
        top = max(0, int(np.ceil(min(y0, b[1], c[1]))))
        bottom = min(height-1, int(np.floor(max(y0, b[1], c[1]))))
        nx, ny = dy*ez - dz*ey, dz*ex - dx*ez
        norm = np.sqrt(nx*nx + ny*ny + det*det)
        light = abs(.32*nx + .45*ny + .83*det) / norm
        intensity = color if wire else min(255., color*(.4 + .65*light) + 42*light**12)
        for y in range(top, bottom+1):
            for x in range(left, right+1):
                u = ((x-x0)*ey - (y-y0)*ex) / det
                v = (dx*(y-y0) - dy*(x-x0)) / det
                w = 1. - u - v
                if min(u, v, w) < -1.e-9 or w*a[3]+u*b[3]+v*c[3] < 0:
                    continue
                if wire and (u*u*det*det > ex*ex+ey*ey and v*v*det*det > dx*dx+dy*dy
                             and w*w*det*det > (ex-dx)**2+(ey-dy)**2):
                    continue
                z = a[2] + u*dz + v*ez
                if z > depth[y, x]:
                    depth[y, x] = z
                    owners[y, x] = part
                    pixels[y, x, 0] = pixels[y, x, 1] = pixels[y, x, 2] = intensity


def render(viewport, width, height, basis, target, scale):
    """Use the editor's current camera, tessellation, visibility and part positions."""
    selected, isolate, wire, section = viewport.display
    pixels = np.empty((height, width, 3), np.uint8)
    pixels[:] = np.rint(np.asarray(viewport.renderer.GetBackground()) * 255)
    owners = np.full((height, width), -1, np.int32)
    depth = np.full((height, width), -np.inf)
    transform = np.column_stack(basis) * (height / (2*scale))
    for part, (name, _, _) in enumerate(viewport.preview):
        actor, _, coords = viewport.actors[name]
        if not actor.GetVisibility():
            continue
        xyz = coords + actor.GetPosition()
        points = np.ones((len(coords), 4))
        points[:, :3] = (xyz - target) @ transform
        points[:, 0] += width / 2
        points[:, 1] += height / 2
        if section.axis != 'Off':
            side = xyz[:, 'XYZ'.index(section.axis)] - section.offset
            points[:, 3] = -side if section.reverse else side
        color = actor.GetProperty().GetColor()[0] * 255
        if name in selected and not isolate:
            color = viewport.selection_color[0] * 255
        _draw(points, viewport.faces[name], depth, owners, pixels, part, color, wire)
    viewport.owners = owners
    return pixels
