# VR headset shell v2 (curved visor) for Fusion.
# Run from Utilities > Scripts and Add-Ins, ideally in a NEW empty design.
#
# Axes (Fusion's default, Y up):
#   X = left/right (+X = wearer's right), Y = up,
#   Z = depth: the screen's front face is at Z=0 and +Z points towards the wearer's face.
#
# Parts are separate named bodies in one component (Fusion Part Designs allow only one):
#   Frame        - screen bay, light shroud, lens plate, eye divider. Exact optics.
#   Back cover   - holds the screen in; carries the IMU shelf and the Pro Micro cradle.
#   Visor        - the curved outer shell. The frame sits inside it on locating pads.
#   Face rim     - slides over the back of the frame and into the visor's rear edge.
#   Lens ring L/R- press in behind the lenses.
#
# Every main size is a user parameter (Modify > Change Parameters). Frame, back cover, rim and
# ring dimensions are linked to the parameters. The visor shape, electronics mounts, nose
# cut-out and face curve use the values at build time: re-run in a new design to change those.
# STLs are exported to the repo's stl/ folder (two levels above this script).

import adsk.core, adsk.fusion, traceback, os

PARAMS = [
    # From Fusion (ExportedParameters.csv)
    ('screenlen', '140 mm', 'Screen incl. frame/board, long side'),
    ('screenHt', '75 mm', 'Screen incl. frame/board, short side'),
    ('screenThick', '10 mm', 'Screen + driver board thickness'),
    ('hdmiCenter', '82.5 mm', 'HDMI centre from the screen left edge'),
    ('HDMIwidth', '23 mm', ''),
    ('USBcenter', '102.75 mm', 'Screen USB centre from the screen left edge'),
    ('USBwidth', '14 mm', ''),
    ('microlen', '55 mm', 'Pro Micro'),
    ('MicroWidth', '18 mm', ''),
    ('microDepth', '20 mm', ''),
    ('IMUlen', '20 mm', 'BNO055 board, left-right'),
    ('IMUwidth', '12 mm', 'BNO055 board, front-back'),
    ('IMUdepth', '20 mm', 'BNO055 board + pins + plug'),
    ('LensToScreen', '35 mm', 'Screen front face to the lens seat'),
    ('LensDia', '38.2 mm', ''),
    ('LensHole', '36 mm', ''),
    ('ipd', '63 mm', 'Lens centre to lens centre'),
    # Design settings
    ('wall', '2.5 mm', 'General wall thickness'),
    ('clr', '0.4 mm', 'Clearance round the screen'),
    ('ledge', '2.5 mm', 'Lip that stops the screen sliding forward'),
    ('backLip', '3 mm', 'Depth of the back cover plug'),
    ('lensEdge', '3 mm', 'Lens edge thickness (measured)'),
    ('lensSeat', '2 mm', 'Ledge the lens rests on'),
    ('lensCB', '5 mm', 'Lens counterbore depth (lens edge + ring)'),
    ('ringFit', '0.1 mm', 'Retaining ring press fit (0.2 was too tight)'),
    ('strapW', '40 mm', 'Strap width (not bought yet)'),
    ('strapT', '3 mm', 'Strap thickness'),
    ('eyeRelief', '12 mm', 'Lens plate to face edge, at the centre'),
    ('faceR', '160 mm', 'Curve that wraps round the face'),
    ('rimFit', '0.3 mm', 'Face rim sleeve clearance'),
    ('visorGap', '3 mm', 'Space between the frame and the visor wall'),
    ('visorBulge', '38 mm', 'Back cover to the front of the visor, at the centre'),
    ('visorFillet', '8 mm', 'Visor edge rounding'),
    ('imuClr', '0.3 mm', 'Clearance round the IMU board'),
    ('imuBoardT', '1.6 mm', 'IMU PCB thickness'),
    # Derived
    ('W_in', 'screenlen + 2*clr', 'Screen bay inside width'),
    ('H_in', 'screenHt + 2*clr', 'Screen bay inside height'),
    ('Wo', 'W_in + 2*wall', 'Frame outside width'),
    ('Ho', 'H_in + 2*wall', 'Frame outside height'),
    ('shW', 'W_in - 2*ledge', 'Light shroud inside width'),
    ('shH', 'H_in - 2*ledge', 'Light shroud inside height'),
    ('backDepth', 'screenThick + clr + backLip', 'Screen front to frame back edge'),
    ('plateFront', 'LensToScreen - lensSeat', 'Screen side of the lens plate'),
    ('faceZ', 'LensToScreen + lensCB', 'Eye side of the lens plate'),
]

app = adsk.core.Application.get()
ui = app.userInterface
Pt = adsk.core.Point3D.create
VI = adsk.core.ValueInput.createByString
H = adsk.fusion.DimensionOrientations.HorizontalDimensionOrientation
V = adsk.fusion.DimensionOrientations.VerticalDimensionOrientation
NEW = adsk.fusion.FeatureOperations.NewBodyFeatureOperation
CUT = adsk.fusion.FeatureOperations.CutFeatureOperation
JOIN = adsk.fusion.FeatureOperations.JoinFeatureOperation
INTERSECT = adsk.fusion.FeatureOperations.IntersectFeatureOperation
design = None
planes = []
warnings = []


def P(expr):
    """Evaluate an expression; returns centimetres (Fusion's internal unit)."""
    return design.unitsManager.evaluateExpression(expr, 'mm')


def g(expr):
    """Evaluate an expression in millimetres."""
    return P(expr) * 10


def f(v):
    return '%.3f mm' % v


def try_(label, fn):
    try:
        return fn()
    except Exception:
        warnings.append(label)
        return None


def plane(comp, zexpr):
    """XY-parallel plane at Z = zexpr."""
    if zexpr == '0':
        return comp.xYConstructionPlane
    inp = comp.constructionPlanes.createInput()
    inp.setByOffset(comp.xYConstructionPlane, VI(zexpr))
    pl = comp.constructionPlanes.add(inp)
    planes.append(pl)
    return pl


def plane_y(comp, y_mm):
    """XZ-parallel plane at model Y = y_mm, whichever way Fusion's XZ normal points."""
    n = comp.xZConstructionPlane.geometry.normal.y
    inp = comp.constructionPlanes.createInput()
    inp.setByOffset(comp.xZConstructionPlane, VI(f(y_mm if n >= 0 else -y_mm)))
    pl = comp.constructionPlanes.add(inp)
    planes.append(pl)
    return pl


def plane_x(comp, x_mm):
    """YZ-parallel plane at model X = x_mm, whichever way Fusion's YZ normal points."""
    n = comp.yZConstructionPlane.geometry.normal.x
    if abs(x_mm) < 1e-9:
        return comp.yZConstructionPlane
    inp = comp.constructionPlanes.createInput()
    inp.setByOffset(comp.yZConstructionPlane, VI(f(x_mm if n >= 0 else -x_mm)))
    pl = comp.constructionPlanes.add(inp)
    planes.append(pl)
    return pl


def sketch(comp, pl, name):
    sk = comp.sketches.add(pl)
    sk.name = name
    return sk


def to_sk(sk, x, y, z):
    """Model point in mm -> point on the sketch plane."""
    p = sk.modelToSketchSpace(Pt(x / 10, y / 10, z / 10))
    return Pt(p.x, p.y, 0)


def place(sk, p, vx, vy, ex, ey):
    """Tie a sketch point to the origin with expressions (or alignment when on an axis)."""
    o, dims, gc = sk.originPoint, sk.sketchDimensions, sk.geometricConstraints
    if abs(vx) < 1e-7:
        try_('align x', lambda: gc.addVerticalPoints(o, p))
    else:
        def dx():
            d = dims.addDistanceDimension(o, p, H, Pt(vx / 2, vy + 0.4, 0))
            d.parameter.expression = 'abs(%s)' % ex
        try_('dim x ' + ex, dx)
    if abs(vy) < 1e-7:
        try_('align y', lambda: gc.addHorizontalPoints(o, p))
    else:
        def dy():
            d = dims.addDistanceDimension(o, p, V, Pt(vx + 0.4, vy / 2, 0))
            d.parameter.expression = 'abs(%s)' % ey
        try_('dim y ' + ey, dy)


def rect(sk, x0, x1, y0, y1):
    """Rectangle on an XY-parallel sketch, fully dimensioned by expressions."""
    vx0, vx1, vy0, vy1 = P(x0), P(x1), P(y0), P(y1)
    lines = sk.sketchCurves.sketchLines.addTwoPointRectangle(Pt(vx0, vy0, 0), Pt(vx1, vy1, 0))
    pts = []
    for i in range(lines.count):
        ln = lines.item(i)
        pts += [ln.startSketchPoint, ln.endSketchPoint]

    def find(x, y):
        return min(pts, key=lambda s: (s.geometry.x - x) ** 2 + (s.geometry.y - y) ** 2)

    p00, p10, p01 = find(vx0, vy0), find(vx1, vy0), find(vx0, vy1)
    dims = sk.sketchDimensions

    def w():
        d = dims.addDistanceDimension(p00, p10, H, Pt((vx0 + vx1) / 2, vy0 - 0.4, 0))
        d.parameter.expression = '(%s) - (%s)' % (x1, x0)

    def h():
        d = dims.addDistanceDimension(p00, p01, V, Pt(vx0 - 0.4, (vy0 + vy1) / 2, 0))
        d.parameter.expression = '(%s) - (%s)' % (y1, y0)

    try_('width', w)
    try_('height', h)
    place(sk, p00, vx0, vy0, x0, y0)


def mrect(sk, a, b):
    """Plain rectangle between two model points (mm) on any sketch plane."""
    sk.sketchCurves.sketchLines.addTwoPointRectangle(to_sk(sk, *a), to_sk(sk, *b))


def circle(sk, cx, cy, dia):
    vx, vy, vd = P(cx), P(cy), P(dia)
    c = sk.sketchCurves.sketchCircles.addByCenterRadius(Pt(vx, vy, 0), vd / 2)

    def d():
        dd = sk.sketchDimensions.addDiameterDimension(c, Pt(vx + vd / 2, vy + vd / 2, 0))
        dd.parameter.expression = dia

    try_('diameter', d)
    place(sk, c.centerSketchPoint, vx, vy, cx, cy)


def poly_xy(sk, pts_mm):
    lines = sk.sketchCurves.sketchLines
    p = [Pt(x / 10, y / 10, 0) for x, y in pts_mm]
    for i in range(len(p)):
        lines.addByTwoPoints(p[i], p[(i + 1) % len(p)])


def arc_profile(sk, a, mid, b, rest):
    """Closed profile: a 3-point arc a-mid-b, then straight lines through `rest` back to a.
    All points are model mm tuples."""
    arc = sk.sketchCurves.sketchArcs.addByThreePoints(to_sk(sk, *a), to_sk(sk, *mid), to_sk(sk, *b))
    pa, pb = to_sk(sk, *a), to_sk(sk, *b)
    s, e = arc.startSketchPoint, arc.endSketchPoint
    if s.geometry.distanceTo(pa) > e.geometry.distanceTo(pa):
        s, e = e, s                      # s is now the arc end at a, e the end at b
    lines = sk.sketchCurves.sketchLines
    prev = e
    for q in rest:
        ln = lines.addByTwoPoints(prev, to_sk(sk, *q))
        prev = ln.endSketchPoint
    lines.addByTwoPoints(prev, s)


def extrude(comp, sk, dist, op, symmetric=False, part=None, names=None):
    """New body: pass names=[...] to name the bodies it creates.
    Cut/join/intersect: pass part='Frame' (or a list of names) so only that part is affected."""
    profs = adsk.core.ObjectCollection.create()
    for i in range(sk.profiles.count):
        profs.add(sk.profiles.item(i))
    ext = comp.features.extrudeFeatures
    inp = ext.createInput(profs, op)
    if symmetric:
        inp.setSymmetricExtent(VI(dist), True)
    else:
        inp.setDistanceExtent(False, VI(dist))
    if op != NEW:
        targets = [part] if isinstance(part, str) else part
        inp.participantBodies = [comp.bRepBodies.itemByName(n) for n in targets]
    feat = ext.add(inp)
    if op == NEW and names:
        for i, n in enumerate(names):
            feat.bodies.item(i).name = n
    return feat


def nose_cut(comp, z_mm, depth, half_bottom, part):
    sk = sketch(comp, plane(comp, f(z_mm)), part + ' nose')
    ho = g('Ho')
    poly_xy(sk, [(-half_bottom, -ho / 2 - 12), (half_bottom, -ho / 2 - 12), (11, -22), (-11, -22)])
    extrude(comp, sk, depth, CUT, part=part)


def port_notches(sk, extra='0 mm'):
    """extra: how much further down from the top edge to cut (back cover needs 10 mm for the plugs)."""
    for c, w in (('hdmiCenter', 'HDMIwidth'), ('USBcenter', 'USBwidth')):
        cx = '(screenlen/2 - %s)' % c   # mirrored: ports measured from the screen's back
        rect(sk, '%s - %s/2 - 0.5 mm' % (cx, w), '%s + %s/2 + 0.5 mm' % (cx, w),
             'H_in/2 - 0.5 mm - %s' % extra, 'Ho/2 + 1 mm')


# ---------------------------------------------------------------------------
def build_frame(c):
    B = 'Frame'
    sk = sketch(c, plane(c, '-backDepth'), 'Frame outline')
    rect(sk, '-Wo/2', 'Wo/2', '-Ho/2', 'Ho/2')
    extrude(c, sk, 'backDepth + faceZ', NEW, names=[B])

    sk = sketch(c, plane(c, '-backDepth'), 'Screen bay')
    rect(sk, '-W_in/2', 'W_in/2', '-H_in/2', 'H_in/2')
    extrude(c, sk, 'backDepth', CUT, part=B)

    sk = sketch(c, c.xYConstructionPlane, 'Light shroud')
    rect(sk, '-shW/2', 'shW/2', '-shH/2', 'shH/2')
    extrude(c, sk, 'plateFront', CUT, part=B)

    sk = sketch(c, plane(c, 'plateFront'), 'Lens holes')
    circle(sk, '-ipd/2', '0 mm', 'LensHole')
    circle(sk, 'ipd/2', '0 mm', 'LensHole')
    extrude(c, sk, 'lensSeat + lensCB', CUT, part=B)

    sk = sketch(c, plane(c, 'LensToScreen'), 'Lens counterbores')
    circle(sk, '-ipd/2', '0 mm', 'LensDia + 0.4 mm')
    circle(sk, 'ipd/2', '0 mm', 'LensDia + 0.4 mm')
    extrude(c, sk, 'lensCB', CUT, part=B)

    sk = sketch(c, c.xYConstructionPlane, 'Eye divider')
    rect(sk, '-1 mm', '1 mm', '-20 mm', 'shH/2 + 0.5 mm')
    extrude(c, sk, 'plateFront + 0.1 mm', JOIN, part=B)

    nose_cut(c, 20, '(faceZ - 20 mm) + 1 mm', 18, B)

    sk = sketch(c, plane(c, '-backDepth'), 'Port notches')
    port_notches(sk)
    extrude(c, sk, 'backDepth - 1 mm', CUT, part=B)

    # Locating pads: centre the frame inside the visor (0.2 mm short of touching).
    sk = sketch(c, c.xYConstructionPlane, 'Locating pads')
    rect(sk, 'Wo/2 - 0.5 mm', 'Wo/2 + visorGap - 0.2 mm', '-10 mm', '10 mm')
    rect(sk, '-(Wo/2 + visorGap - 0.2 mm)', '-(Wo/2 - 0.5 mm)', '-10 mm', '10 mm')
    for x0, x1 in ((-55, -35), (45, 60)):
        rect(sk, f(x0), f(x1), 'Ho/2 - 0.5 mm', 'Ho/2 + visorGap - 0.2 mm')
    for x0, x1 in ((-55, -35), (35, 55)):
        rect(sk, f(x0), f(x1), '-(Ho/2 + visorGap - 0.2 mm)', '-(Ho/2 - 0.5 mm)')
    extrude(c, sk, '25 mm', JOIN, part=B)

    # Side screw pilots: 3.2 mm (drilled 3.2 was snug), from the side pad face 6.6 mm in (stops 1.2 mm short of
    # the inside of the light shroud). Side wall here is 5 mm + 3.3 mm pad = 8.3 mm of PLA.
    for sx in (1, -1):
        xc = sx * (g('Wo') / 2 - 0.2)                 # centre of the 7.2 mm long cut
        sk = sketch(c, plane_x(c, xc), 'Side screw pilot')
        sk.sketchCurves.sketchCircles.addByCenterRadius(to_sk(sk, xc, 0, SIDE_SCREW_Z), 0.16)
        extrude(c, sk, '7.2 mm', CUT, symmetric=True, part=B)


def build_back_cover(c):
    """Back cover plus the electronics, which sit in front of it inside the visor's bulge.
    IMU: flat, plain side UP, header row on the FRONT edge (away from the wearer), pins and
    plug pointing DOWN. It slides into its slot from the wearer's right (+X)."""
    B = 'Back cover'
    sk = sketch(c, plane(c, '-backDepth - wall'), 'Cover plate')
    rect(sk, '-Wo/2', 'Wo/2', '-Ho/2', 'Ho/2')
    extrude(c, sk, 'wall', NEW, names=[B])
    sk = sketch(c, plane(c, '-backDepth'), 'Cover plug')
    rect(sk, '-(W_in/2 - 0.1 mm)', 'W_in/2 - 0.1 mm', '-(H_in/2 - 0.1 mm)', 'H_in/2 - 0.1 mm')  # firm push fit
    extrude(c, sk, 'backLip - 0.2 mm', JOIN, part=B)
    sk = sketch(c, plane(c, '-backDepth - wall'), 'Cover notches')
    port_notches(sk, '10 mm')   # plugs sit 10 mm further in than the board edge
    extrude(c, sk, 'wall + backLip', CUT, part=B)

    zb = -(g('backDepth') + g('wall'))          # front face of the cover plate
    # --- IMU shelf ---
    bl, bw, bt, ic = g('IMUlen'), g('IMUwidth'), g('imuBoardT'), g('imuClr')
    IMU_X = 15.0                                # shifted right to clear the deeper HDMI notch
    sx0, sx1 = IMU_X - bl / 2 - 3.5, IMU_X + bl / 2 + 4        # shelf block, left to right
    board_back = zb - 0.3
    board_front = board_back - (bw + 2 * ic)
    shelf_front = board_front - 4.5             # wall in front of the board edge
    y_board = 33.0                              # underside of the board
    y_top = y_board + bt + 2 * ic + 1.5         # 1.5 mm roof over the plain side
    sk = sketch(c, plane(c, f(shelf_front)), 'IMU shelf')
    rect(sk, f(sx0), f(sx1), f(y_board - 5), f(y_top))
    extrude(c, sk, f(zb - shelf_front + 0.1), JOIN, part=B)
    # Slot for the board, open at the +X end so it slides in.
    sk = sketch(c, plane(c, f(board_front)), 'IMU slot')
    rect(sk, f(IMU_X - bl / 2 - ic), f(sx1 + 1), f(y_board), f(y_board + bt + 2 * ic))
    extrude(c, sk, f(board_back - board_front), CUT, part=B)
    # Open underneath for the components, header pins and plug; a 1.4 mm ledge holds the back edge.
    sk = sketch(c, plane(c, f(shelf_front - 1)), 'IMU underside')
    rect(sk, f(IMU_X - bl / 2 + 1), f(sx1 + 1), f(y_board - 6), f(y_board + 0.05))
    extrude(c, sk, f(board_back - 1.4 - (shelf_front - 1)), CUT, part=B)

    # --- Pro Micro cradle: open at the front and at the -X end for the USB plug ---
    ml, mw, md = g('microlen') + 0.6, g('MicroWidth') + 0.6, g('microDepth') + 0.6
    py0 = -33.0
    sk = sketch(c, plane(c, f(zb - md)), 'Pro Micro cradle')
    rect(sk, f(-ml / 2 - 2), f(ml / 2 + 2), f(py0 - 2), f(py0 + mw + 2))
    extrude(c, sk, f(md + 0.1), JOIN, part=B)
    sk = sketch(c, plane(c, f(zb - md - 1)), 'Pro Micro pocket')
    rect(sk, f(-ml / 2 - 3), f(ml / 2), f(py0), f(py0 + mw))
    extrude(c, sk, f(md + 1), CUT, part=B)

    # --- Screw posts: reach forward to 0.3 mm short of the visor's inside face ---
    z_tip = visor_front_z(SCREW_X) + 0.3
    sk = sketch(c, plane(c, f(z_tip)), 'Screw posts')
    for sx in (-SCREW_X, SCREW_X):
        circle(sk, f(sx), f(SCREW_Y), '9 mm')
    extrude(c, sk, f(zb - z_tip + 0.1), JOIN, part=B)
    # --- ON/OFF plunger guide: tube from the cover to just short of the visor ---
    zt = visor_front_z(BTN_X) + 0.3
    sk = sketch(c, plane(c, f(zt)), 'Button tube')
    circle(sk, f(BTN_X), f(BTN_Y), '10 mm')
    extrude(c, sk, f(zb - zt + 0.1), JOIN, part=B)
    sk = sketch(c, plane(c, f(zt - 1)), 'Button tube bore')     # 7 mm bore: the plunger flange slides in it
    circle(sk, f(BTN_X), f(BTN_Y), '7.4 mm')
    extrude(c, sk, f(zb - zt + 1), CUT, part=B)
    sk = sketch(c, plane(c, f(zb - 1)), 'Button shaft hole')    # 5.2 mm (prints ~4.6) through plate and plug
    circle(sk, f(BTN_X), f(BTN_Y), '5.2 mm')
    extrude(c, sk, f(g('wall') + g('backLip') + 2), CUT, part=B)

    # 3.2 mm pilot holes (drilled 3.2 was snug), 10 mm deep, for M3 screws cut straight into the PLA
    sk = sketch(c, plane(c, f(z_tip - 1)), 'Screw pilots')
    for sx in (-SCREW_X, SCREW_X):
        circle(sk, f(sx), f(SCREW_Y), '3.6 mm')   # prints about 3.2 mm (drilled 3.2 was snug)
    extrude(c, sk, '11 mm', CUT, part=B)



# --- Screw points: 2 x M3 x 8 mm through the visor front into posts on the back cover ---
SCREW_X = 15.0        # mm either side of centre (visor front is nearly flat here)
SCREW_Y = 7.0         # mm above centre: clear of the IMU shelf (top) and Pro Micro (bottom)
# Screen ON/OFF button: measured 57 mm past the HDMI centre (26 mm from that end of the
# board) and 50 mm in from the socket edge. A printed plunger reaches it through the visor.
BTN_X = 140.0 / 2 - 26.0 + 1.0  # same mirrored convention as the ports; tuned with two test prints
BTN_Y = 75.0 / 2 - 50.0 + 3.5   # board top (socket edge) minus 50 mm; +3.5 after first test print
SIDE_SCREW_Z = 12.0   # side screws (visor to frame pads): centre height 0, 12 mm towards the face


def visor_front_z(x, inner=True):
    """Z of the visor front at sideways position x (on the plan arc), outer or inner face."""
    import math
    hw = g('Wo') / 2 + g('visorGap') + g('wall')
    zb = -(g('backDepth') + g('wall'))
    zf = zb - g('visorBulge')
    R = (hw * hw + 24.0 * 24.0) / (2 * 24.0)        # circle through (-hw,zf+24),(0,zf),(hw,zf+24)
    z_out = zf + R - math.sqrt(R * R - x * x)
    if not inner:
        return z_out
    slope = x / math.sqrt(R * R - x * x)
    return z_out + g('wall') * math.sqrt(1 + slope * slope)


def edges_except(body, face):
    skip = {face.edges.item(i).tempId for i in range(face.edges.count)}
    out = adsk.core.ObjectCollection.create()
    for i in range(body.edges.count):
        e = body.edges.item(i)
        if e.tempId not in skip:
            out.add(e)
    return out


def rear_face(body):
    flat = [body.faces.item(i) for i in range(body.faces.count)
            if body.faces.item(i).geometry.surfaceType == adsk.core.SurfaceTypes.PlaneSurfaceType]
    return max(flat, key=lambda fc: fc.centroid.z)


def fillet(c, edges, radius_mm):
    fl = c.features.filletFeatures
    inp = fl.createInput()
    try:
        inp.edgeSetInputs.addConstantRadiusEdgeSet(edges, VI(f(radius_mm)), True)
    except AttributeError:
        inp.addConstantRadiusEdgeSet(edges, VI(f(radius_mm)), True)
    return fl.add(inp)


def build_visor(c):
    B = 'Visor'
    hw = g('Wo') / 2 + g('visorGap') + g('wall')    # outside half-width
    hh = g('Ho') / 2 + g('visorGap') + g('wall')    # outside half-height
    zb = -(g('backDepth') + g('wall'))
    zf = zb - g('visorBulge')                       # front of the visor, at the centre
    zr = g('faceZ') - 4                             # rear edge; the face rim tucks 4 mm inside

    # Plan view: curved front, straight sides.
    sk = sketch(c, c.xZConstructionPlane, 'Visor plan')
    arc_profile(sk, (-hw, 0, zf + 24), (0, 0, zf), (hw, 0, zf + 24), [(hw, 0, zr), (-hw, 0, zr)])
    extrude(c, sk, f(2 * hh), NEW, symmetric=True, names=[B])

    # Side view: the front also curves top to bottom.
    sk = sketch(c, c.yZConstructionPlane, 'Visor side')
    arc_profile(sk, (0, hh + 0.5, zf + 27), (0, 0, zf - 6), (0, -hh - 0.5, zf + 27),
                [(0, -hh - 1, zr + 5), (0, hh + 1, zr + 5)])
    extrude(c, sk, f(2 * hw + 20), INTERSECT, symmetric=True, part=B)

    # Round every edge except the open back, trying smaller radii if Fusion refuses.
    body = c.bRepBodies.itemByName(B)
    done = False
    for r in (g('visorFillet'), 6, 4, 2.5):
        try:
            fillet(c, edges_except(body, rear_face(body)), r)
            done = True
            if r != g('visorFillet'):
                warnings.append('visor fillet reduced to %.1f mm' % r)
            break
        except Exception:
            body = c.bRepBodies.itemByName(B)
    if not done:
        warnings.append('visor edges could not be rounded')

    # Hollow it out, open at the back.
    body = c.bRepBodies.itemByName(B)
    faces = adsk.core.ObjectCollection.create()
    faces.add(rear_face(body))
    sh = c.features.shellFeatures
    inp = sh.createInput(faces, False)
    inp.insideThickness = VI('wall')
    sh.add(inp)

    # Cable slot in the top, above the screen's HDMI/USB notches.
    sk = sketch(c, plane_y(c, hh - 1.2), 'Screen cable slot')
    # Mirrored to match port_notches (ports measured from the screen's back).
    x_h = g('screenlen') / 2 - g('hdmiCenter') + g('HDMIwidth') / 2 + 3
    x_u = g('screenlen') / 2 - g('USBcenter') - g('USBwidth') / 2 - 3
    mrect(sk, (x_h, hh - 1.2, zb - 0.5), (x_u, hh - 1.2, -1))
    extrude(c, sk, '8 mm', CUT, symmetric=True, part=B)
    # Pro Micro USB cable exit underneath, by the cradle's open end.
    sk = sketch(c, plane_y(c, -(hh - 1.2)), 'USB exit')
    ml = g('microlen') + 0.6
    mrect(sk, (-ml / 2 - 22, -(hh - 1.2), zb - 9), (-ml / 2 - 4, -(hh - 1.2), zb - 1))
    extrude(c, sk, '8 mm', CUT, symmetric=True, part=B)

    nose_cut(c, 15, f(zr - 15 + 1), 24, B)

    # 3.4 mm clearance holes for the two M3 screws into the back cover posts.
    z_out = visor_front_z(SCREW_X, inner=False)
    sk = sketch(c, plane(c, f(z_out - 3)), 'Screw holes')
    for sx in (-SCREW_X, SCREW_X):
        circle(sk, f(sx), f(SCREW_Y), '4 mm')   # clearance: screw needed a 3.2 mm drilled pilot
    extrude(c, sk, '12 mm', CUT, part=B)

    # 4 mm clearance holes in both side walls for the M3 screws into the frame's side pads.
    # Teardrop: the visor prints rim down, so print 'up' is -Z. The point on the -Z side
    # means the hole roof prints as a 45 degree slope instead of sagging into an oval.
    import math
    sk = sketch(c, plane_x(c, 0), 'Side screw holes')
    r = 2.0
    zc = SIDE_SCREW_Z
    sk.sketchCurves.sketchCircles.addByCenterRadius(to_sk(sk, 0, 0, zc), r / 10)
    apex = to_sk(sk, 0, 0, zc - r * math.sqrt(2))
    t1 = to_sk(sk, 0, r / math.sqrt(2), zc - r / math.sqrt(2))
    t2 = to_sk(sk, 0, -r / math.sqrt(2), zc - r / math.sqrt(2))
    ln = sk.sketchCurves.sketchLines
    ln.addByTwoPoints(apex, t1); ln.addByTwoPoints(t1, t2); ln.addByTwoPoints(t2, apex)
    extrude(c, sk, f(2 * hw + 10), CUT, symmetric=True, part=B)

    # Hole for the ON/OFF plunger (vertical when printed rim down, so it prints round).
    zo = visor_front_z(BTN_X, inner=False)
    sk = sketch(c, plane(c, f(zo - 3)), 'Button hole')
    circle(sk, f(BTN_X), f(BTN_Y), '5.2 mm')
    extrude(c, sk, '12 mm', CUT, part=B)

    # Strap loops: a bar standing off each side, the strap wraps round it.
    st, sw = g('strapT'), g('strapW')
    sk = sketch(c, plane(c, '20 mm'), 'Strap loop blocks')
    for s in (1, -1):
        a, b = sorted((s * (hw - 0.4), s * (hw + st + 5)))
        mrect(sk, (a, -sw / 2 - 4, 20), (b, sw / 2 + 4, 20))
    extrude(c, sk, '12 mm', JOIN, part=B)
    sk = sketch(c, plane(c, '19 mm'), 'Strap loop gaps')
    for s in (1, -1):
        a, b = sorted((s * (hw + 0.6), s * (hw + 0.6 + st + 0.8)))
        mrect(sk, (a, -sw / 2 - 1, 19), (b, sw / 2 + 1, 19))
    extrude(c, sk, '14 mm', CUT, part=B)


def build_face_rim(c):
    B = 'Face rim'
    out_w = 'Wo/2 + visorGap - 0.3 mm'      # fits inside the visor's rear edge
    out_h = 'Ho/2 + visorGap - 0.3 mm'
    sk = sketch(c, plane(c, 'faceZ - 8 mm'), 'Rim outline')
    rect(sk, '-(%s)' % out_w, out_w, '-(%s)' % out_h, out_h)
    extrude(c, sk, '8 mm + eyeRelief + 30 mm', NEW, names=[B])
    sk = sketch(c, plane(c, 'faceZ - 8 mm'), 'Sleeve')
    rect(sk, '-(Wo/2 + rimFit)', 'Wo/2 + rimFit', '-(Ho/2 + rimFit)', 'Ho/2 + rimFit')
    extrude(c, sk, '8 mm', CUT, part=B)
    sk = sketch(c, plane(c, 'faceZ'), 'Face opening')
    rect(sk, '-W_in/2', 'W_in/2', '-H_in/2', 'H_in/2')
    extrude(c, sk, 'eyeRelief + 40 mm', CUT, part=B)
    # Wrap round the face: cut away everything inside a big circle seen from above.
    sk = sketch(c, c.xZConstructionPlane, 'Face curve')
    zc = P('faceZ + eyeRelief + faceR')
    sk.sketchCurves.sketchCircles.addByCenterRadius(sk.modelToSketchSpace(Pt(0, 0, zc)), P('faceR'))
    extrude(c, sk, '300 mm', CUT, symmetric=True, part=B)
    nose_cut(c, g('faceZ') - 9, '80 mm', 20, B)


def build_rings(c):
    names = ['Lens ring L', 'Lens ring R']
    sk = sketch(c, plane(c, 'LensToScreen + lensEdge'), 'Ring outside')
    for s in ('-', ''):
        circle(sk, '%sipd/2' % s, '0 mm', 'LensDia + 0.4 mm + 2*ringFit')
    feat = extrude(c, sk, 'lensCB - lensEdge', NEW)
    # Name by position so L really is the wearer's left (-X).
    bodies = sorted((feat.bodies.item(i) for i in range(feat.bodies.count)),
                    key=lambda b: b.boundingBox.minPoint.x)
    for b, n in zip(bodies, names):
        b.name = n
    sk = sketch(c, plane(c, 'LensToScreen + lensEdge'), 'Ring inside')
    for s in ('-', ''):
        circle(sk, '%sipd/2' % s, '0 mm', 'LensHole - 2 mm')
    extrude(c, sk, 'lensCB - lensEdge', CUT, part=names)


def build_plunger(c):
    """ON/OFF plunger: 4 mm shaft, 6 mm flange trapped inside the back cover tube (it can't
    pass the 5.2 mm holes either way). Rests 1.5 mm off the screen-facing face of the cover
    plug, sticks 6 mm out of the visor. Drop it into the tube before fitting the visor."""
    B = 'Plunger'
    z_tip = -(g('backDepth') - g('backLip') + 0.2)           # level with the plug's screen-side face
    z_vi = visor_front_z(BTN_X)                               # visor inside face
    z_top = visor_front_z(BTN_X, inner=False) - 14.0          # 14 mm proud of the visor
    sk = sketch(c, plane(c, f(z_top)), 'Plunger shaft')
    circle(sk, f(BTN_X), f(BTN_Y), '4 mm')
    extrude(c, sk, f(z_tip - z_top), NEW, names=[B])
    sk = sketch(c, plane(c, f(z_vi + 0.2)), 'Plunger flange')
    circle(sk, f(BTN_X), f(BTN_Y), '6 mm')
    extrude(c, sk, '2 mm', JOIN, part=B)


def build_cover_test(c):
    """Thin test piece: same outline, plug and holes as the back cover, no posts/shelf/tube.
    Push it into the frame and look through the button hole to check it lines up."""
    B = 'Back_cover_test'
    zb = -g('backDepth')
    sk = sketch(c, plane(c, f(zb - 1.0)), 'Test plate')
    rect(sk, '-Wo/2', 'Wo/2', '-Ho/2', 'Ho/2')
    extrude(c, sk, '1 mm', NEW, names=[B])
    sk = sketch(c, plane(c, f(zb)), 'Test plug rim')
    rect(sk, '-(W_in/2 - 0.1 mm)', 'W_in/2 - 0.1 mm', '-(H_in/2 - 0.1 mm)', 'H_in/2 - 0.1 mm')
    rect(sk, '-(W_in/2 - 1.7 mm)', 'W_in/2 - 1.7 mm', '-(H_in/2 - 1.7 mm)', 'H_in/2 - 1.7 mm')
    prof = adsk.core.ObjectCollection.create()
    big = max((sk.profiles.item(i) for i in range(sk.profiles.count)),
              key=lambda pr: pr.areaProperties().area)
    small = min((sk.profiles.item(i) for i in range(sk.profiles.count)),
                key=lambda pr: pr.areaProperties().area)
    ext = c.features.extrudeFeatures
    inp = ext.createInput(small if sk.profiles.count > 1 else big, JOIN)
    inp.setDistanceExtent(False, VI('backLip - 0.2 mm'))
    inp.participantBodies = [c.bRepBodies.itemByName(B)]
    ext.add(inp)
    sk = sketch(c, plane(c, f(zb - 2)), 'Test notches')
    port_notches(sk, '10 mm')
    extrude(c, sk, 'backLip + 3 mm', CUT, part=B)
    sk = sketch(c, plane(c, f(zb - 2)), 'Test holes')
    circle(sk, f(BTN_X), f(BTN_Y), '5.2 mm')
    for sx in (-SCREW_X, SCREW_X):
        circle(sk, f(sx), f(SCREW_Y), '3.6 mm')
    extrude(c, sk, 'backLip + 3 mm', CUT, part=B)


def export_stls(comp, folder):
    em = design.exportManager
    for i in range(comp.bRepBodies.count):
        body = comp.bRepBodies.item(i)
        path = os.path.join(folder, body.name.replace(' ', '_') + '.stl')

        def go():
            opts = em.createSTLExportOptions(body, path)
            opts.meshRefinement = adsk.fusion.MeshRefinementSettings.MeshRefinementHigh
            em.execute(opts)
        try_('export ' + body.name, go)


def run(context):
    global design
    try:
        design = adsk.fusion.Design.cast(app.activeProduct)
        if not design:
            ui.messageBox('Open a Fusion design first (File > New Design).')
            return
        design.designType = adsk.fusion.DesignTypes.ParametricDesignType
        root = design.rootComponent
        if root.occurrences.count or root.bRepBodies.count:
            if ui.messageBox('This design already has parts. Build the VR shell into it anyway?\n'
                             '(Best run in a new, empty design.)', 'VR shell',
                             adsk.core.MessageBoxButtonTypes.YesNoButtonType) != adsk.core.DialogResults.DialogYes:
                return

        params = design.userParameters
        for name, expr, comment in PARAMS:
            if not params.itemByName(name):
                params.add(name, VI(expr), 'mm', comment)

        build_frame(root)
        build_back_cover(root)
        build_visor(root)
        build_face_rim(root)
        build_rings(root)
        build_plunger(root)
        build_cover_test(root)
        for pl in planes:
            pl.isLightBulbOn = False

        # cad/VRShell/VRShell.py -> <repo>/stl
        folder = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'stl')
        os.makedirs(folder, exist_ok=True)
        export_stls(root, folder)

        msg = 'VR shell built: %d bodies.\nSTLs saved to:\n%s' % (root.bRepBodies.count, folder)
        if warnings:
            msg += '\n\nNotes (the model is still usable):\n- ' + '\n- '.join(warnings[:15])
        ui.messageBox(msg, 'VR shell')
    except Exception:
        ui.messageBox('VR shell script failed - send this to Claude:\n\n' + traceback.format_exc())
