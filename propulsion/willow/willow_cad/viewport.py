"""Orthographic, depth-tested display of WILLOW's export tessellation."""

from math import cos, sin

import os

import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
from vtkmodules.vtkCommonCore import vtkPoints
from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData, vtkPlane
from vtkmodules.vtkFiltersCore import vtkCleanPolyData, vtkFeatureEdges, vtkPolyDataNormals
from vtkmodules.vtkRenderingCore import (
    vtkActor, vtkLight, vtkPolyDataMapper, vtkPropPicker, vtkRenderer, vtkRenderWindow, vtkWindowToImageFilter,
)
import vtkmodules.vtkRenderingOpenGL2  # Register the render-window backend.

from .branding import LIGHT
from .inspection import View


def _rgb(hex_color):
    return tuple(channel / 255 for channel in bytes.fromhex(hex_color[1:]))


class Viewport:
    """Keep the mesh actors across camera movements. Render on demand into Tk."""

    def __init__(self, theme=LIGHT):
        self.window = None
        self.owners = None
        self.faces = {}
        if os.environ.get("WILLOW_RENDERER", "").lower() == "software":
            from .software_viewport import render
            self.render_software = render
        else:
            self.window = vtkRenderWindow()
            self.window.SetOffScreenRendering(True)
            self.window.SetMultiSamples(4)
        self.renderer = vtkRenderer()
        self.set_theme(theme)
        if self.window is not None:
            self.window.AddRenderer(self.renderer)
        self.renderer.AutomaticLightCreationOff()
        for position, intensity in (((-2, 3, 4), 0.90), ((3, 1, 2), 0.55), ((0, 2, -3), 0.65)):
            light = vtkLight()
            light.SetLightTypeToCameraLight()
            light.SetPosition(*position)
            light.SetFocalPoint(0, 0, 0)
            light.SetIntensity(intensity)
            self.renderer.AddLight(light)
        self.camera = self.renderer.GetActiveCamera()
        self.camera.ParallelProjectionOn()
        if self.window is not None:
            self.capture = vtkWindowToImageFilter()
            self.capture.SetInput(self.window)
            self.capture.SetInputBufferTypeToRGB()
            self.capture.ReadFrontBufferOff()
            self.capture.ShouldRerenderOff()
        self.preview = None
        self.actors = {}
        self.picker = vtkPropPicker()

    def set_theme(self, theme):
        """Repaint the existing actors without touching CAD or the camera."""
        self.renderer.SetBackground(*_rgb(theme.canvas))
        # Neutral reflectance keeps the blade curvature visible in black and white.
        light = theme == LIGHT
        self.wire_color = (0.,) * 3 if light else (1.,) * 3
        self.surface_color = (.165,) * 3 if light else (.94,) * 3
        self.edge_color = (.035,) * 3 if light else (.32,) * 3
        self.selection_color = (.59,) * 3 if light else (1.,) * 3
        self.display = None

    def _load(self, preview):
        self.renderer.RemoveAllViewProps()
        self.actors.clear()
        self.faces.clear()
        for name, vertices, triangles in preview:
            coords = np.asarray(vertices, dtype=np.float32)
            if self.window is None:
                self.faces[name] = np.asarray(triangles, dtype=np.int64).reshape(-1, 3)
                # Reuse the same actor transforms, visibility and camera without a GL context.
                self.actors[name] = (vtkActor(), vtkActor(), coords)
                continue
            points = vtkPoints()
            points.SetData(numpy_to_vtk(coords, deep=True))
            cells = vtkCellArray()
            cells.SetData(3, numpy_to_vtkIdTypeArray(np.asarray(triangles, np.int64).ravel(), deep=True))
            mesh = vtkPolyData()
            mesh.SetPoints(points)
            mesh.SetPolys(cells)
            weld = vtkCleanPolyData()
            weld.SetInputData(mesh)
            normals = vtkPolyDataNormals()
            normals.SetInputConnection(weld.GetOutputPort())
            normals.SetFeatureAngle(37)
            mapper = vtkPolyDataMapper()
            mapper.SetInputConnection(normals.GetOutputPort())
            actor = vtkActor()
            actor.SetMapper(mapper)
            material = actor.GetProperty()
            material.SetInterpolationToPhong()
            material.SetAmbient(0.24)
            material.SetDiffuse(0.68)
            material.SetSpecular(0.34)
            material.SetSpecularPower(35)
            self.renderer.AddActor(actor)
            edges = vtkFeatureEdges()
            edges.SetInputConnection(weld.GetOutputPort())
            edges.SetFeatureAngle(48)
            edges.ManifoldEdgesOff()
            edges.NonManifoldEdgesOff()
            line_mapper = vtkPolyDataMapper()
            line_mapper.SetInputConnection(edges.GetOutputPort())
            line_mapper.ScalarVisibilityOff()
            line_mapper.SetResolveCoincidentTopologyToPolygonOffset()
            edge_actor = vtkActor()
            edge_actor.SetMapper(line_mapper)
            edge_actor.GetProperty().LightingOff()
            self.renderer.AddActor(edge_actor)
            self.actors[name] = (actor, edge_actor, coords)
        self.preview = preview
        self.display = None

    def _appearance(self, selected, isolate, wire, inspection):
        visible = set(selected) if isolate and selected else set(self.actors) - set(inspection.hidden)
        if not visible.intersection(self.actors):
            visible = set(self.actors)
        plane = None
        if inspection.axis != "Off":
            plane = vtkPlane()
            index = "XYZ".index(inspection.axis)
            normal = np.eye(3)[index]
            plane.SetOrigin(*(normal * inspection.offset))
            plane.SetNormal(*(-normal if inspection.reverse else normal))
        # Spread along the shaft in assembled order. Both actors move as a pair.
        order = list(self.actors)
        if inspection.gap:
            order.sort(key=lambda key: self.actors[key][2][:, 2].mean())
        displayed = []
        for i, name in enumerate(order):
            actor, edges, points = self.actors[name]
            shift = (0., 0., inspection.gap*(i-(len(order)-1)/2))
            for obj in (actor, edges):
                obj.SetPosition(*shift)
                if self.window is None:
                    continue
                obj.GetMapper().RemoveAllClippingPlanes()
                if plane is not None:
                    obj.GetMapper().AddClippingPlane(plane)
            if name in visible:
                displayed.append(points + shift if inspection.gap else points)
            actor.SetVisibility(name in visible)
            prop = actor.GetProperty()
            prop.SetLighting(not wire)
            if wire:
                prop.SetRepresentationToWireframe()
                prop.SetColor(*self.wire_color)
                prop.SetLineWidth(1.5 if name in selected and not isolate else 1.)
            else:
                prop.SetRepresentationToSurface()
                prop.SetColor(*self.surface_color)
                prop.SetSpecularColor(1., 1., 1.)
            edges.SetVisibility(name in visible and not wire)
            highlight = name in selected and not isolate
            edges.GetProperty().SetColor(*(self.selection_color if highlight else self.edge_color))
            edges.GetProperty().SetLineWidth(1.5 if highlight else 1.)
        all_points = np.concatenate(displayed)
        self.center = (all_points.min(axis=0) + all_points.max(axis=0)) / 2
        self.relative = all_points - self.center
        self.distance = max(np.linalg.norm(np.ptp(all_points, axis=0)) * 2, 1.0)
        self.display = (selected, isolate, wire, inspection)

    def pick(self, x, y):
        if self.window is None:
            if self.owners is None or not (0 <= y < self.owners.shape[0] and 0 <= x < self.owners.shape[1]):
                return None
            index = self.owners[y, x]
            return self.preview[index][0] if index >= 0 else None
        if not self.picker.Pick(x, self.window.GetSize()[1] - 1 - y, 0, self.renderer):
            return None
        actor = self.picker.GetActor()
        return next((name for name, (solid, edges, _) in self.actors.items()
                     if actor == solid or actor == edges), None)

    def rgb(self, preview, width, height, yaw, pitch, zoom, *, selected=(), isolate=False, wire=False,
            pan=(0, 0), inspection=View()):
        if preview is not self.preview:
            self._load(preview)
        if self.display != (selected, isolate, wire, inspection):
            self._appearance(selected, isolate, wire, inspection)
        view = np.array((cos(pitch)*cos(yaw), cos(pitch)*sin(yaw), sin(pitch)))
        up = np.array((0., 1., 0.))
        if abs(up @ view) > 0.999:
            up = np.array((0., 0., 1.))
        right = np.cross(up, view)
        right /= np.linalg.norm(right)
        up = np.cross(view, right)
        x, y = self.relative @ right, self.relative @ up
        target = self.center + right*(x.max()+x.min())/2 + up*(y.max()+y.min())/2
        scale = max(float(np.ptp(y)), float(np.ptp(x)) * height / width) / (2 * 0.84 * zoom)
        target = target + (up * pan[1] - right * pan[0]) * (2 * scale / height)
        self.camera.SetFocalPoint(*target)
        self.camera.SetPosition(*(target + view*self.distance))
        self.camera.SetViewUp(*up)
        self.camera.SetParallelScale(scale)
        if self.window is None:
            return self.render_software(self, width, height, (right, -up, view), target, scale)
        self.window.SetSize(width, height)
        self.renderer.ResetCameraClippingRange()
        self.window.Render()
        self.capture.Modified()
        self.capture.Update()
        pixels = np.asarray(self.capture.GetOutput().GetPointData().GetScalars())
        return pixels.reshape(height, width, 3)[::-1].copy()

    def close(self):
        if self.window is not None:
            self.window.Finalize()
