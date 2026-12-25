"""r022 - Brick & Louver Elevator Machine Vent. CC0-1.0.

A hollow brick shaft head on a limestone curb. Intake louvers on three sides, a
service door on the fourth, and a hipped standing-seam copper cap with a relief vent.

Blender +Z up, metres, origin at base centre. The front faces -Y.
Every mesh is written out as explicit triangles so that a rebuild is identical.
"""
import bpy
from math import cos, sin, pi, radians, hypot
from mathutils import Vector as V
from kit.lib.materials import load_material

X, Y, Z = V((1, 0, 0)), V((0, 1, 0)), V((0, 0, 1))

BRICK = 'aged_red_brick'
STONE = 'limestone_coping'
STEEL = 'galvanized_steel'
COPPER = 'oxidized_copper'
IRON = 'cast_iron_dark'
FELT = 'roof_membrane_slate'

# Brick bond. The kit texture holds 4 bricks by 8 courses, so u and v get their own
# scale: 217 mm bricks (as on the r003 chimney) on true 75 mm courses.
BRICK_U = 1.15
UNIT = 0.25 / BRICK_U
COURSE = 0.075
HX = 3.5 * UNIT          # seven bricks wide
HY = 2.5 * UNIT          # five bricks deep
CURB = 0.12              # top of limestone, first bed joint
WYTHE = UNIT / 2


def course(k):
    return CURB + k * COURSE


class Mesh:
    """One node per material and assembly."""

    def __init__(self, name, stock, scale=1.5):
        self.name, self.stock, self.scale = 'r022_' + name, stock, scale
        self.verts, self.tris, self.uvs = [], [], []

    def planar(self, pts, n):
        """World-scale mapping: v runs up the face, u runs to the viewer's right."""
        up = Z if abs(n.z) < 0.95 else Y
        right = up.cross(n).normalized()
        up = n.cross(right)
        return [(p.dot(right) * self.scale, p.dot(up) * self.scale) for p in pts]

    def poly(self, pts, uv=None, ids=None, toward=None):
        pts = [V(p) for p in pts]
        n = (pts[1] - pts[0]).cross(pts[2] - pts[0]).normalized()
        if toward is not None and n.dot(toward) < 0:
            pts, n = pts[::-1], -n
            uv = uv[::-1] if uv else None
        if uv is None:
            uv = self.planar(pts, n)
        if ids is None:
            base = len(self.verts)
            self.verts.extend(pts)
            ids = range(base, base + len(pts))
        for k in range(1, len(pts) - 1):
            self.tris.append((ids[0], ids[k], ids[k + 1]))
            self.uvs.extend((uv[0], uv[k], uv[k + 1]))

    def loft(self, rings, uv=None, caps=True, closed=False):
        """Skin successive rings, counter-clockwise about the direction of travel."""
        base, n, m = len(self.verts), len(rings[0]), len(rings)
        rings = [[V(p) for p in r] for r in rings]
        for r in rings:
            self.verts.extend(r)
        for j in range(m if closed else m - 1):
            h = (j + 1) % m
            for i in range(n):
                k = (i + 1) % n
                self.poly([rings[j][i], rings[j][k], rings[h][k], rings[h][i]],
                          uv and [uv(j, i), uv(j, i + 1), uv(j + 1, i + 1), uv(j + 1, i)],
                          [base + j * n + i, base + j * n + k, base + h * n + k, base + h * n + i])
        if caps and not closed:
            self.poly(rings[0][::-1])
            self.poly(rings[-1])

    def box(self, c, size, axes=(X, Y, Z), cut=0.0, uv=None):
        """Block with chamfered arrises. axes is right-handed; uv maps (face axis, a, b)."""
        c = V(c)
        h = [s / 2 for s in size]

        def corner(sg, ax):
            q = [h[i] if i == ax else h[i] - cut for i in range(3)]
            return c + sum((axes[i] * (sg[i] * q[i]) for i in range(3)), V())

        for ax in range(3):
            a, b = (ax + 1) % 3, (ax + 2) % 3
            for s in (-1, 1):
                pts, st = [], []
                for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    sg = [0, 0, 0]
                    sg[ax], sg[a], sg[b] = s, sa, sb
                    pts.append(corner(sg, ax))
                    st.append((sg[0], sg[1], sg[2]))
                self.poly(pts, uv and [uv(q) for q in st], toward=axes[ax] * s)
                if cut and s == 1:
                    for sa in (-1, 1):
                        for s2 in (-1, 1):
                            e = []
                            for sb, face in ((-1, ax), (1, ax), (1, a), (-1, a)):
                                sg = [0, 0, 0]
                                sg[ax], sg[a], sg[b] = s2, sa, sb
                                e.append((corner(sg, face), tuple(sg)))
                            self.poly([p for p, _ in e], uv and [uv(q) for _, q in e],
                                      toward=axes[ax] * s2 + axes[a] * sa)
        if cut:
            for sx in (-1, 1):
                for sy in (-1, 1):
                    for sz in (-1, 1):
                        sg = (sx, sy, sz)
                        self.poly([corner(sg, i) for i in range(3)], uv and [uv(sg)] * 3,
                                  toward=axes[0] * sx + axes[1] * sy + axes[2] * sz)

    def lathe(self, c, profile, n=20, axis=Z, closed=False):
        """Turn (height, radius) pairs about an axis."""
        c, w = V(c), V(axis).normalized()
        u = (X if abs(w.x) < 0.8 else Y).cross(w).normalized()
        v = w.cross(u)
        run = [0.0]
        loop = list(profile) + [profile[0]]
        for a, b in zip(loop, loop[1:]):
            run.append(run[-1] + hypot(a[0] - b[0], a[1] - b[1]))
        girth = 2 * pi * max(r for _, r in profile)
        self.loft([[c + w * h + (u * cos(2 * pi * i / n) + v * sin(2 * pi * i / n)) * r
                    for i in range(n)] for h, r in profile],
                  lambda j, i: (i / n * girth * self.scale, run[j] * self.scale), True, closed)

    def rod(self, a, b, r, n=12, ease=0.0):
        a, b = V(a), V(b)
        L = (b - a).length
        prof = [(0, r), (L, r)] if not ease else [(0, r - ease), (ease, r), (L - ease, r), (L, r - ease)]
        self.lathe(a, prof, n, b - a)

    def tube(self, path, r, side, n=10):
        """Round bar bent in the plane whose normal is side."""
        path, side = [V(p) for p in path], V(side).normalized()
        rings, run = [], [0.0]
        for j, p in enumerate(path):
            t = (path[min(j + 1, len(path) - 1)] - path[max(j - 1, 0)]).normalized()
            q = t.cross(side)
            rings.append([p + (side * cos(2 * pi * i / n) + q * sin(2 * pi * i / n)) * r for i in range(n)])
            run.append(run[-1] + ((path[j + 1] - p).length if j + 1 < len(path) else 0))
        self.loft(rings, lambda j, i: (i / n * 2 * pi * r * self.scale, run[j] * self.scale))

    def hexbolt(self, p, axis, r=0.009, h=0.007):
        self.lathe(p, [(0, r), (h * 0.7, r), (h, r * 0.8)], 6, axis)

    def girdle(self, profile, top=False, uv=None):
        """Run a moulding round the shaft with mitred corners. profile: (offset, z)."""
        rings = [[V((sx * (HX + o), sy * (HY + o), z)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
                 for o, z in profile]
        for a, b in zip(rings, rings[1:]):
            for i in range(4):
                k = (i + 1) % 4
                q = [a[i], a[k], b[k], b[i]]
                self.poly(q, uv and uv(i, q))
        if top:
            self.poly(rings[-1])

    def finish(self):
        me = bpy.data.meshes.new(self.name)
        me.from_pydata(self.verts, [], self.tris)
        me.update()
        layer = me.uv_layers.new(name='UVMap')
        for i, c in enumerate(self.uvs):
            layer.data[i].uv = c
        for p in me.polygons:
            p.use_smooth = True
        me.set_sharp_from_angle(angle=radians(38))
        me.materials.append(load_material(self.stock))
        ob = bpy.data.objects.new(self.name, me)
        bpy.context.collection.objects.link(ob)
        return ob


class Elevation:
    """Local frame of one wall: s to the viewer's right, z up, d out of the brick face."""

    def __init__(self, index):
        self.right = (X, Y, -X, -Y)[index]
        self.out = (-Y, X, Y, -X)[index]
        self.half, self.reach = ((HX, HY), (HY, HX))[index % 2]
        # Distance round the shaft at s = 0, so that the bond turns every corner.
        self.start = (HX, 2 * HX + HY, 3 * HX + 2 * HY, 4 * HX + 3 * HY)[index]
        self.axes = (self.right, Z, self.out)

    def at(self, s, z, d=0.0):
        return self.right * s + Z * z + self.out * (self.reach + d)

    def bond(self, s, z):
        return ((self.start + s) * BRICK_U, (z - CURB) / (8 * COURSE))

    def block(self, mesh, s, z, d, size, cut=0.0, uv=None):
        """Box placed by centre s, centre z and centre d; size is (s, z, d)."""
        mesh.box(self.at(s, z, d), size, self.axes, cut, uv)


FRONT, EAST, REAR, WEST = [Elevation(i) for i in range(4)]
LOUVER = (course(4), course(12))
DOOR = (course(2), course(12))
WALL_TOP = course(17)


def one_brick(pick, turned, share=1.0):
    """Map a block to a single brick of the texture, clear of its mortar."""
    row = pick % 8
    col = (pick * 5 // 3) % 4
    u0 = col * 0.25 + (0.125 if row % 2 == 0 else 0.0) + 0.016
    v0 = row / 8 + 0.014
    du, dv = (0.25 - 0.032) * share, 0.125 - 0.028

    def uv(sg):
        s, z, d = sg
        if turned:
            return (u0 + du * (0.5 + 0.44 * z + 0.05 * d), v0 + dv * (0.5 - 0.40 * s + 0.09 * d))
        return (u0 + du * (0.5 + 0.44 * s + 0.05 * d), v0 + dv * (0.5 + 0.40 * z + 0.09 * d))
    return uv


def curb():
    stone = Mesh('Limestone_curb', STONE, 1.2)
    felt = Mesh('Membrane_upstand', FELT, 1.4)
    bar = Mesh('Curb_termination_bar', STEEL, 2.2)
    through = Mesh('Through_wall_flashing', COPPER, 1.25)
    stone.girdle([(0.040, 0.0), (0.040, CURB - 0.012), (0.030, CURB - 0.002), (-0.06, CURB)])
    # Roofing felt climbs a cant strip, then the face of the curb.
    felt.girdle([(0.118, 0.0), (0.118, 0.006), (0.104, 0.009), (0.054, 0.052), (0.046, 0.066),
                 (0.046, 0.088), (0.039, 0.088)])
    bar.girdle([(0.045, 0.070), (0.050, 0.070), (0.050, 0.092), (0.039, 0.094)])
    for wall in (FRONT, EAST, REAR, WEST):
        n = 6 if wall.half == HX else 4
        for i in range(n):
            s = (i - (n - 1) / 2) * 2 * wall.half / n
            bar.hexbolt(wall.at(s, 0.081, 0.050), wall.out, 0.007, 0.005)
    # Copper drip under the first course.
    through.girdle([(-0.02, CURB - 0.004), (0.020, CURB - 0.001), (0.026, CURB - 0.012), (0.029, CURB - 0.011),
                    (0.023, CURB + 0.004), (-0.004, CURB + 0.007)])
    return stone, felt, bar, through


def masonry(stone):
    brick = Mesh('Brick_shaft', BRICK)
    trim = Mesh('Soldier_lintels_and_dentils', BRICK)
    iron = Mesh('Lintel_angles', IRON, 1.8)
    pick = 0
    for wall, bricks, (z0, z1) in ((FRONT, 5, LOUVER), (EAST, 3, LOUVER), (REAR, 3, DOOR), (WEST, 3, LOUVER)):
        half = bricks * UNIT / 2
        cols = [-wall.half, -half, half, wall.half]
        rows = [CURB, z0, z1, WALL_TOP]
        for i in range(3):
            for j in range(3):
                if i == 1 and j == 1:
                    continue
                q = [(cols[i], rows[j]), (cols[i + 1], rows[j]), (cols[i + 1], rows[j + 1]), (cols[i], rows[j + 1])]
                brick.poly([wall.at(s, z) for s, z in q], [wall.bond(s, z) for s, z in q])
        for side in (-1, 1):       # jamb returns, half a brick deep
            q = [(z0, 0), (z1, 0), (z1, -WYTHE), (z0, -WYTHE)]
            brick.poly([wall.at(side * half, z, d) for z, d in q],
                       [wall.bond(side * (half + d), z) for z, d in q], toward=wall.right * -side)
        brick.poly([wall.at(s, z0, d) for s, d in ((-half, 0), (half, 0), (half, -WYTHE), (-half, -WYTHE))], toward=Z)

        # Soldier course on a steel angle, three soldiers to each brick below.
        count = bricks * 3 + 3
        pitch = UNIT / 3
        wall.block(stone, 0, course(13.5), -0.018, (count * pitch - 0.004, 3 * COURSE - 0.008, 0.044))
        wall.block(iron, 0, course(12) + 0.004, -0.045, (2 * half + 0.13, 0.008, 0.120), 0.0015)
        for i in range(count):
            pick += 1
            lean = 0.0015 * ((pick * 7) % 5 - 2)
            wall.block(trim, (i - (count - 1) / 2) * pitch, course(13.5) + 0.004, -0.011 + lean,
                       (pitch - 0.010, 3 * COURSE - 0.016, 0.050), 0.004, one_brick(pick * 3, True))
        # Header dentils carry the corbel.
        n = 7 if wall.half == HX else 5
        for i in range(n):
            pick += 1
            wall.block(trim, (i - (n - 1) / 2) * UNIT, course(16.5) - 0.001, 0.008,
                       (0.099, COURSE - 0.008, 0.064), 0.004, one_brick(pick * 5, False, 0.5))

        if wall is not REAR:
            wall.block(stone, 0, course(3.5), -0.025, (2 * half + UNIT / 2, COURSE, 0.150), 0.007)
            for side in (-1, 1):   # lead-coated plugs over the sill anchors
                stone.lathe(wall.at(side * (half - 0.04), course(3.5), 0.049), [(0, 0.011), (0.003, 0.009)], 12, wall.out)

    def corbel_uv(i, q):
        wall = (FRONT, EAST, REAR, WEST)[i]
        k = wall.half / (wall.half + 0.045)
        if abs(q[0].z - q[2].z) < 1e-6:
            return None
        return [wall.bond(p.dot(wall.right) * k, p.z) for p in q]
    brick.girdle([(0.0, WALL_TOP), (0.045, WALL_TOP), (0.045, course(18))], uv=corbel_uv)
    return brick, trim, iron


# Storm blade, as a centre line in (d, z): drip hook, slope, rear water stop.
BLADE = [(-0.036, -0.013), (-0.026, -0.010), (-0.024, 0.001), (-0.093, 0.056), (-0.094, 0.069)]


def thicken(line, t):
    left, right = [], []
    for i, p in enumerate(line):
        nn = []
        for a, b in ((i - 1, i), (i, i + 1)):
            if a >= 0 and b < len(line):
                dx, dy = line[b][0] - line[a][0], line[b][1] - line[a][1]
                L = hypot(dx, dy)
                nn.append((-dy / L, dx / L))
        nx, ny = sum(q[0] for q in nn) / len(nn), sum(q[1] for q in nn) / len(nn)
        k = t / 2 / (nx * nx + ny * ny)
        left.append((p[0] + nx * k, p[1] + ny * k))
        right.append((p[0] - nx * k, p[1] - ny * k))
    return left + right[::-1]


def louvers():
    frame = Mesh('Louver_frames', STEEL, 2.8)
    blades = Mesh('Storm_louver_blades', STEEL, 2.8)
    dark = Mesh('Plenum_and_bird_screens', IRON, 1.5)
    outline = thicken(BLADE, 0.0045)
    z0, z1 = LOUVER
    rim = 0.040
    for wall, bricks, bays in ((FRONT, 5, 2), (EAST, 3, 1), (WEST, 3, 1)):
        half = bricks * UNIT / 2
        deep = -0.070
        for side in (-1, 1):
            wall.block(frame, side * (half - rim / 2), (z0 + z1) / 2, deep, (rim, z1 - z0, 0.114), 0.003)
        wall.block(frame, 0, z1 - rim / 2, deep, (2 * half - 2 * rim, rim, 0.114), 0.003)
        if bays == 2:
            wall.block(frame, 0, (z0 + z1 - rim) / 2 + 0.006, deep + 0.004, (0.054, z1 - z0 - rim - 0.004, 0.114), 0.003)
        # Drain pan, turned down over the limestone sill.
        pan = [(-0.127, z0 - 0.004), (0.032, z0 - 0.004), (0.036, z0 + 0.003), (-0.010, z0 + 0.018), (-0.127, z0 + 0.040)]
        frame.loft([[wall.at(s, z, d) for d, z in pan[::-1]] for s in (-half + 0.002, half - 0.002)])
        edges = [-half + rim, half - rim] if bays == 1 else [-half + rim, -0.027, 0.027, half - rim]
        for a, b in zip(edges[::2], edges[1::2]):
            for i in range(7):
                z = z0 + 0.052 + i * 0.0725
                blades.loft([[wall.at(s, z + h, d) for d, h in outline] for s in (a - 0.004, b + 0.004)], caps=False)
        for s in ([-half + rim / 2, half - rim / 2] + ([] if bays == 1 else [0.0])):
            for z in (z0 + 0.075, (z0 + z1) / 2, z1 - 0.05):
                frame.hexbolt(wall.at(s, z, -0.0135 if s else -0.0095), wall.out)
        # Mesh screen and the unlit plenum behind it.
        for i in range(1, int(2 * half / 0.055)):
            s = -half + i * 2 * half / int(2 * half / 0.055)
            wall.block(dark, s, (z0 + z1) / 2, -0.133, (0.003, z1 - z0, 0.003))
        for i in range(1, 11):
            wall.block(dark, 0, z0 + i * (z1 - z0) / 11, -0.136, (2 * half, 0.003, 0.003))
        back = -0.205
        ring = [(-half, z0), (half, z0), (half, z1), (-half, z1)]
        dark.poly([wall.at(s, z, back) for s, z in ring], toward=wall.out)
        mid = wall.at(0, (z0 + z1) / 2, -0.15)
        for i in range(4):
            a, b = ring[i], ring[(i + 1) % 4]
            pts = [wall.at(*a, -WYTHE), wall.at(*b, -WYTHE), wall.at(*b, back), wall.at(*a, back)]
            dark.poly(pts, toward=mid - sum(pts, V()) / 4)
    return frame, blades, dark


def service_door():
    leaf = Mesh('Service_door', STEEL, 2.6)
    iron = Mesh('Door_hardware', IRON, 2.2)
    brass = Mesh('Padlock_and_glands', COPPER, 2.6)
    w = REAR
    half, (z0, z1) = 1.5 * UNIT, DOOR
    mid = (z0 + z1) / 2
    for side in (-1, 1):
        w.block(leaf, side * (half - 0.018), mid, -0.055, (0.036, z1 - z0, 0.080), 0.003)
    w.block(leaf, 0, z1 - 0.018, -0.055, (2 * half - 0.072, 0.036, 0.080), 0.003)
    w.block(iron, 0, z0 + 0.009, -0.040, (2 * half, 0.018, 0.118), 0.003)
    # Leaf, set 4 mm clear of the frame, with a pressed panel and lower slots.
    lw, lz0, lz1 = half - 0.040, z0 + 0.022, z1 - 0.040
    w.block(leaf, 0, (lz0 + lz1) / 2, -0.045, (2 * lw, lz1 - lz0, 0.040), 0.004)
    w.block(iron, 0, mid, -0.082, (2 * half - 0.05, z1 - z0 - 0.02, 0.012))
    w.block(leaf, 0, lz1 - 0.215, -0.0235, (2 * lw - 0.10, 0.33, 0.010), 0.0045)
    w.block(iron, 0, lz0 + 0.135, -0.0245, (0.36, 0.150, 0.004))
    for i in range(5):
        z = lz0 + 0.076 + i * 0.028
        hood = [(-0.026, 0.0), (-0.009, -0.004), (-0.007, -0.001), (-0.026, 0.021)]
        leaf.loft([[w.at(s, z + h, d) for d, h in hood[::-1]] for s in (-0.172, 0.172)])
    # Strap hinges on the left, seen from outside.
    for z in (lz0 + 0.045 + 0.20, lz1 - 0.06):
        w.block(iron, -lw + 0.100, z, -0.0150, (0.200, 0.030, 0.012), 0.003)
        for k in range(3):
            iron.rod(w.at(-half + 0.040, z - 0.036 + k * 0.025, -0.008), w.at(-half + 0.040, z - 0.013 + k * 0.025, -0.008), 0.009, 12)
        w.block(iron, -half + 0.020, z, -0.012, (0.032, 0.066, 0.008), 0.002)
        for s in (0.045, 0.105, 0.165):
            leaf.hexbolt(w.at(-lw + s, z, -0.009), w.out, 0.008, 0.005)
    # Pull handle, hasp and padlock.
    hs, hz = lw - 0.055, lz1 - 0.25
    for dz in (-0.062, 0.062):
        iron.lathe(w.at(hs, hz + dz, -0.020), [(0, 0.017), (0.007, 0.017), (0.010, 0.013)], 16, w.out)
    grip = [(-0.062, -0.012), (-0.062, 0.016), (-0.057, 0.027), (-0.046, 0.032),
            (0.046, 0.032), (0.057, 0.027), (0.062, 0.016), (0.062, -0.012)]
    iron.tube([w.at(hs, hz + a, d) for a, d in grip], 0.0075, w.right)
    lz = hz - 0.115
    w.block(iron, lw - 0.010, lz, -0.016, (0.120, 0.034, 0.010), 0.002)
    w.block(iron, lw - 0.012, lz, -0.004, (0.010, 0.022, 0.020), 0.002)
    w.block(brass, lw - 0.012, lz - 0.046, 0.002, (0.038, 0.034, 0.016), 0.003)
    bow = [(-0.012, -0.034), (-0.012, -0.012)] + [(-0.012 * cos(a * pi / 6), -0.012 + 0.012 * sin(a * pi / 6)) for a in range(1, 6)] + [(0.012, -0.012), (0.012, -0.034)]
    leaf.tube([w.at(lw - 0.012 + a, lz + b, 0.002) for a, b in bow], 0.003, w.out, 8)

    # Power feed: junction box, conduit, straps and a roof boot.
    cs, cd = 0.565, 0.060
    w.block(leaf, cs, 0.90, 0.042, (0.150, 0.200, 0.084), 0.004)
    w.block(leaf, cs, 0.90, 0.087, (0.162, 0.212, 0.008), 0.003)
    for a in (-1, 1):
        for b in (-1, 1):
            iron.hexbolt(w.at(cs + a * 0.066, 0.90 + b * 0.091, 0.091), w.out, 0.006, 0.004)
    leaf.rod(w.at(cs, 0.020, cd), w.at(cs, 0.803, cd), 0.0135, 14)
    brass.rod(w.at(cs, 0.772, cd), w.at(cs, 0.801, cd), 0.021, 12, 0.003)
    for z in (0.62, 0.26):
        w.block(iron, cs, z, 0.038, (0.034, 0.022, 0.076), 0.003)
        w.block(iron, cs, z, 0.003, (0.092, 0.022, 0.006), 0.0015)
        for a in (-1, 1):
            iron.hexbolt(w.at(cs + a * 0.034, z, 0.006), w.out, 0.006, 0.004)
    iron.lathe(w.at(cs, 0.0, cd), [(0.012, 0.048), (0.040, 0.044), (0.062, 0.028), (0.112, 0.021), (0.118, 0.0150)], 18)
    return leaf, iron, brass


EAVE, RIDGE = 1.500, 1.620
EX, EY, RX = HX + 0.069, HY + 0.069, 0.30


def cap():
    sheet = Mesh('Copper_cap_flashing', COPPER, 1.25)     # texture seams every 0.2 m
    seams = Mesh('Copper_standing_seams', COPPER, 1.25)
    top = course(18)
    sheet.girdle([(0.040, top - 0.018), (0.052, top - 0.018), (0.074, top - 0.031), (0.078, top - 0.028),
                  (0.063, top - 0.010), (0.066, EAVE - 0.004), (0.069, EAVE)])
    a, b, c, d = [V((sx * EX, sy * EY, EAVE)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    l, r = V((-RX, 0, RIDGE)), V((RX, 0, RIDGE))
    for face in ((a, b, r, l), (b, c, r), (c, d, l, r), (d, a, l)):
        sheet.poly(face)

    def seam(p, q, along):
        """Folded rib from eave to hip, square to its sheet."""
        t = (q - p).normalized()
        n = along.cross(t).normalized()
        if n.z < 0:
            n = -n
        s = t.cross(n)
        w = 0.0065
        prof = [(-w, -0.004), (w, -0.004), (w, 0.017), (w * 0.4, 0.022), (-w * 0.4, 0.022), (-w, 0.017)]
        prof = prof if s.cross(n).dot(t) > 0 else prof[::-1]
        seams.loft([[o + s * u + n * v for u, v in prof] for o in (p + t * 0.004, q - t * 0.002)])

    rise = RIDGE - EAVE
    for i in range(-3, 4):
        x = i * 0.2
        f = min(1.0, (EX - abs(x)) / (EX - RX))
        for s in (-1, 1):
            seam(V((x, s * EY, EAVE)), V((x, s * EY * (1 - f), EAVE + rise * f)), X)
    for i in range(-2, 3):
        y = i * 0.2
        f = 1 - abs(y) / EY
        for s in (-1, 1):
            seam(V((s * EX, y, EAVE)), V((s * (EX + (RX - EX) * f), y, EAVE + rise * f)), Y)
    roll = V((0, 0, 0.006))
    for p, q in ((a, l), (b, r), (c, r), (d, l), (l, r)):
        seams.rod(p + roll, q + roll, 0.015, 12, 0.004)
    for p in (l, r):
        seams.lathe(p - Z * 0.012, [(0, 0.026), (0.026, 0.026), (0.036, 0.019), (0.040, 0.008)], 16)

    # Relief vent astride the ridge.
    hood = Mesh('Relief_vent_hood', STEEL, 2.8)
    throat = Mesh('Relief_vent_throat', IRON, 2.0)
    sheet.lathe((0, 0, 0), [(1.572, 0.172), (1.588, 0.170), (1.622, 0.118), (1.632, 0.112), (1.690, 0.112),
                            (1.693, 0.108), (1.690, 0.104), (1.600, 0.104)], 32)
    throat.rod((0, 0, 1.60), (0, 0, 1.668), 0.1035, 24)
    seams.lathe((0, 0, 0), [(1.638, 0.111), (1.638, 0.119), (1.643, 0.121), (1.648, 0.119), (1.648, 0.111)], 32)
    hood.lathe((0, 0, 0), [(1.724, 0.020), (1.716, 0.150), (1.705, 0.168), (1.703, 0.173), (1.708, 0.175), (1.722, 0.170),
                           (1.746, 0.146), (1.766, 0.104), (1.778, 0.056), (1.782, 0.018)], 32)
    throat.lathe((0, 0, 0), [(1.776, 0.020), (1.786, 0.020), (1.792, 0.013)], 12)
    for i in range(4):
        q = (cos(pi / 4 + i * pi / 2) * 0.0985, sin(pi / 4 + i * pi / 2) * 0.0985)
        throat.rod((q[0], q[1], 1.65), (q[0], q[1], 1.725), 0.006, 8)
    return sheet, seams, hood, throat


def build():
    stone, *base = curb()
    parts = [*base, *masonry(stone), stone, *louvers(), *service_door(), *cap()]
    for part in parts:
        part.finish()
