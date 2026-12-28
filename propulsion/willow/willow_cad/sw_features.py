"""Build editable SOLIDWORKS feature trees in fresh part documents."""

from math import dist, isclose, isfinite, tau

from .native_features import Extrude, RadialLoft, Revolve


def invoke(owner, name, *args):
    """Avoid makepy's default-member calls and implicit VARIANT conversions."""
    if hasattr(owner, "_oleobj_"):
        from win32com.client.dynamic import DumbDispatch
        owner = DumbDispatch(owner._oleobj_)
        owner._FlagAsMethod(name)
    return getattr(owner, name)(*args)


def array(values, *, strings=False):
    import pythoncom
    from win32com.client import VARIANT
    return VARIANT(pythoncom.VT_ARRAY | (pythoncom.VT_BSTR if strings else pythoncom.VT_R8), tuple(values))


def _required(value, operation):
    if value is None or value is False:
        raise RuntimeError(f"SolidWorks rejected {operation}.")
    return value


def _select(feature, mark=0, append=False):
    _required(invoke(feature, "Select2", append, mark), f"selection of {feature.Name}")


def _named(feature, name):
    _required(feature, name)
    feature.Name = name
    if feature.Name != name:
        raise RuntimeError(f"SolidWorks did not retain the feature name {name}.")
    return feature


def _features(doc, kind):
    feature = invoke(doc, "FirstFeature")
    while feature is not None:
        if invoke(feature, "GetTypeName2") == kind:
            yield feature
        feature = invoke(feature, "GetNextFeature")


def _latest(doc, kind, name):
    feature = invoke(doc, "FeatureByPositionReverse", 0)
    if feature is None or invoke(feature, "GetTypeName2") != kind:
        candidates = list(_features(doc, kind))
        feature = candidates[-1] if candidates else None
    return _named(feature, name)


def _feature_error(feature):
    import pythoncom
    from win32com.client import VARIANT
    warning = VARIANT(pythoncom.VT_BOOL | pythoncom.VT_BYREF, False)
    code = invoke(feature, "GetErrorCode2", warning)
    if code != 0:
        raise RuntimeError(f"{feature.Name} reported SolidWorks feature code {code}.")


def _meters(point):
    return tuple(value/1000 for value in point)


def _local(point, transform):
    """Map model mm into the active sketch's axes (SW row-vector transform)."""
    vector = _meters(point)
    if transform is None:
        return vector
    xyz = tuple(transform[9+i] + transform[12] * sum(vector[k]*transform[3*k+i] for k in range(3))
                for i in range(3))
    if not all(map(isfinite, xyz)) or abs(xyz[2]) > 1e-7:
        raise RuntimeError("The sketch plane does not match the WILLOW datum.")
    return xyz[0], xyz[1], 0.


def _draw(manager, curve, transform, project=None):
    def place(point):
        if project is not None:
            axis, offset = project
            point = list(point)
            point[axis] = offset
        return _local(point, transform)

    points = tuple(map(place, curve.points))
    if curve.kind == "circle":
        segment = invoke(manager, "CreateCircleByRadius", *points[0], dist(*points))
    elif curve.kind == "line":
        segment = invoke(manager, "CreateLine", *points[0], *points[1])
    elif curve.kind == "arc":
        a, mid, b = points
        segment = invoke(manager, "Create3PointArc", *a, *b, *mid)
    elif curve.kind == "spline":
        segment = invoke(manager, "CreateSpline2", array(v for p in points for v in p), False)
    else:
        raise ValueError(f"Unknown sketch element {curve.kind}")
    _required(segment, f"sketch {curve.kind}")


def _solid_loft(manager):
    args = (False, False, False, 1., 0, 0, 0., 0., False, False, False, 0., 0., 0, True, False, True, 0)
    # Match HELIX's typed loft call. COM needs three shorts, not Python's default longs.
    if not hasattr(manager, "_oleobj_"):
        return manager.InsertProtrusionBlend2(*args)
    import pythoncom
    from win32com.client.dynamic import DumbDispatch
    ole = manager._oleobj_
    b, d, s = pythoncom.VT_BOOL, pythoncom.VT_R8, pythoncom.VT_I2
    types = (b, b, b, d, s, s, d, d, b, b, b, d, d, s, b, b, b, pythoncom.VT_I4)
    feature = ole.InvokeTypes(ole.GetIDsOfNames("InsertProtrusionBlend2"), 0, pythoncom.DISPATCH_METHOD,
                              (pythoncom.VT_DISPATCH, 0), tuple((t, 1) for t in types), *args)
    return DumbDispatch(feature) if feature is not None else None


class PartWriter:
    def __init__(self, doc):
        self.doc = doc
        self.manager = doc.FeatureManager
        # Standard plane feature order works with localized templates.
        planes = list(_features(doc, "RefPlane"))
        if len(planes) < 3:
            raise RuntimeError("Choose a part template with the three standard origin planes.")
        self.front, self.top, self.right = planes[:3]
        self.names = []
        self.clear()
        _select(self.top)
        _select(self.right, append=True)
        _required(invoke(doc, "InsertAxis2", True), "the Z axis")
        self.axis = _latest(doc, "RefAxis", "WILLOW centerline")
        self.clear()

    def clear(self):
        invoke(self.doc, "ClearSelection2", True)

    def record(self, feature, name):
        _named(feature, name)
        self.names.append(name)
        self.clear()
        return feature

    def sketch(self, name, profiles, plane=None, project=None):
        self.clear()
        manager = self.doc.SketchManager
        if plane is not None:
            _select(plane)
        insert = "InsertSketch" if plane is not None else "Insert3DSketch"
        invoke(manager, insert, True)
        active = _required(invoke(self.doc, "GetActiveSketch2"), f"{name} sketch")
        matrix = tuple(active.ModelToSketchTransform.ArrayData) if plane is not None else None
        old = manager.AddToDB
        try:
            manager.AddToDB = True
            for profile in profiles:
                for element in profile:
                    _draw(manager, element, matrix, project)
        finally:
            manager.AddToDB = old
            invoke(manager, insert, True)
        kind = "ProfileFeature" if plane is not None else "3DProfileFeature"
        return _latest(self.doc, kind, name + " profile"), matrix

    def revolve(self, op):
        sketch, _ = self.sketch(op.name, [op.profile], self.top)
        self.clear()
        _select(sketch)
        _select(self.axis, 4, True)
        feature = invoke(self.manager, "FeatureRevolve2", True, True, False, op.cut, False, False,
                         0, 0, tau, 0., False, False, 0., 0., 0, 0., 0., op.merge, False, True)
        self.record(feature, op.name)

    def extrude(self, op):
        plane = self.right if op.axis == "X" else self.front
        index = 0 if op.axis == "X" else 2
        symmetric = abs(op.start + op.end) < 1e-7
        # A mid-plane boss/cut spans both rails. All other cuts start at the
        # high end of an explicit offset plane and travel toward decreasing X/Z.
        if not symmetric:
            self.clear()
            _select(plane)
            constraint = 8 | (256 if op.end < 0 else 0)  # Distance | OptionFlip
            _required(invoke(self.manager, "InsertRefPlane", constraint, abs(op.end)/1000,
                             0, 0., 0, 0.), op.name + " plane")
            plane = _latest(self.doc, "RefPlane", op.name + " plane")
        sketch, matrix = self.sketch(op.name, op.profiles, plane, (index, 0. if symmetric else op.end))
        if not symmetric and abs(matrix[11] + op.end / 1000 * matrix[index*3+2]) > 1e-7:
            raise RuntimeError(f"{op.name} plane offset is incorrect.")
        self.clear()
        _select(sketch)
        reverse = not symmetric and matrix[index*3+2] < 0
        depth = (op.end - op.start)/1000
        common = (True, False, reverse, 6 if symmetric else 0, 0, depth, 0., False, False, False, False,
                  0., 0., False, False, False, False)
        if op.cut:
            feature = invoke(self.manager, "FeatureCut4", *common, False, False, True,
                             False, False, False, 0, 0., False, True)
        else:
            feature = invoke(self.manager, "FeatureExtrusion3", *common, True, False, True, 0, 0., False)
        self.record(feature, op.name)

    def pattern(self, op):
        sketches = [self.sketch(f"{op.name} {i+1}", [section])[0]
                    for i, section in enumerate(op.sections)]
        self.clear()
        selection = self.doc.SelectionManager
        for i, (sketch, section) in enumerate(zip(sketches, op.sections, strict=True), 1):
            _select(sketch, 1, True)
            # Pin each connector to the middle of a straight edge, off the vertices.
            a, b = next(edge.points for edge in section if edge.kind == "line")
            mid = _meters(tuple((x+y)/2 for x, y in zip(a, b)))
            _required(invoke(selection, "SetSelectionPoint2", i, 1, *mid), "loft connector")
        seed = self.record(_solid_loft(self.manager), op.name + " loft")
        _select(self.axis, 1)
        _select(seed, 4, True)
        feature = invoke(self.manager, "FeatureCircularPattern4", op.instances, tau, False,
                         "", True, True, False)
        self.record(feature, op.name + " pattern")
        if invoke(feature, "GetDefinition").TotalInstances != op.instances:
            raise RuntimeError(f"Unexpected pattern count for {op.name}.")

    def build(self, part, volume_mm3, progress):
        for op in part.features:
            progress(f"{part.name} / {op.name}")
            if isinstance(op, Revolve):
                self.revolve(op)
            elif isinstance(op, Extrude):
                self.extrude(op)
            elif isinstance(op, RadialLoft):
                self.pattern(op)
            else:
                raise ValueError(f"Unknown feature {op}")
        _required(invoke(self.doc, "ForceRebuild3", False), "part rebuild")
        for name in self.names:
            _feature_error(_required(invoke(self.doc, "FeatureByName", name), name))
        return validate_body(self.doc, part.name, volume_mm3)


def validate_body(doc, name, volume_mm3):
    bodies = invoke(doc, "GetBodies2", 0, False) or ()
    if len(bodies) != 1 or invoke(doc, "GetBodies2", 1, False):
        raise RuntimeError(f"{name} must contain exactly one solid and no sheet bodies.")
    body, = bodies
    faults = body.Check3
    if faults is not None and faults.Count != 0:
        raise RuntimeError(f"SolidWorks found geometry faults in {name}.")
    volume = invoke(body, "GetMassProperties", 1.)[3] * 1e9
    tolerance = .01 if name == "Impeller" else .0001
    if not isfinite(volume) or not isclose(volume, volume_mm3, rel_tol=tolerance):
        raise RuntimeError(f"{name} volume {volume:.3f} differs from {volume_mm3:.3f} mm³.")
    return volume
