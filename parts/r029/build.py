"""Anemometer & Weather Station Mast · CC0-1.0 · Blender +Z up, metres."""
import bpy
from math import cos, sin, sqrt, pi, radians, atan2
from mathutils import Vector as V, Matrix
from kit.lib.materials import load_material

Z = V((0, 0, 1))
X = V((1, 0, 0))
Y = V((0, 1, 0))
TAU = pi * 2

IRON = 'cast_iron_dark'
PATINA = 'oxidized_copper'
ZINC = 'galvanized_steel'
SATIN = 'brushed_aluminum'
CLAY = 'terracotta_clay'
STONE = 'limestone_coping'
GLASS = 'frosted_skylight_glass'


def radial(a):
    return X * cos(a) + Y * sin(a)


def frame(axis):
    w = V(axis).normalized()
    u = (Y if abs(w.dot(Y)) < .9 else Z).cross(w).normalized()
    return u, w.cross(u), w


class Surface:
    """Group by assembly, with local-scale UV coordinates for each fabricated part."""
    def __init__(self, name, stock, scale=1.65):
        self.name = 'r029_' + name.replace(' • ', ' ').replace(' ', '_').replace('-', '_')
        self.stock = stock
        self.scale = scale
        self.verts = []
        self.faces = []
        self.uv = []

    def face(self, ids, uv=None):
        if uv is None:
            ps = [self.verts[i] for i in ids]
            n = (ps[1] - ps[0]).cross(ps[2] - ps[0])
            a, b, c = [abs(v) for v in n.normalized()]
            if c + .0001 >= max(a, b):
                u, v = X, Y
            elif a + .0001 >= b:
                u, v = Y, Z
            else:
                u, v = X, Z
            uv = [(p.dot(u) * self.scale, p.dot(v) * self.scale) for p in ps]
        # Use explicit diagonals so curved quads triangulate identically on ARM and x86.
        for k in range(1, len(ids)-1):
            self.faces.append((ids[0], ids[k], ids[k+1]))
            self.uv.extend((uv[0], uv[k], uv[k+1]))

    def rows(self, rings, close=False, caps=True, tex=None):
        """Join successive CCW cross-sections. Viewed from the last row, +Z is out."""
        base = len(self.verts)
        rows, n = len(rings), len(rings[0])
        for ring in rings:
            self.verts.extend(ring)
        for j in range(rows if close else rows-1):
            a = base + j*n
            b = base + ((j+1) % rows)*n
            for i in range(n):
                k = (i+1) % n
                uv = None if tex is None else [
                    tex(j,i), tex(j,i+1), tex(j+1,i+1), tex(j+1,i)]
                self.face([a+i, a+k, b+k, b+i], uv)
        if caps and not close:
            self.face([base+i for i in reversed(range(n))])
            self.face([base+n*(rows-1)+i for i in range(n)])

    def lathe(self, center, profile, n=32, axis=Z, loop=False, offset=0, uvscale=None):
        """Turn a profile of (distance, radius) pairs. A loop leaves a real bore."""
        u, v, w = frame(axis)
        center = V(center)
        dirs = [cos(TAU*i/n+offset)*u + sin(TAU*i/n+offset)*v for i in range(n)]
        rings = [[center+w*z+d*r for d in dirs] for z, r in profile]
        length = [0.]
        for i in range(len(profile)):
            a, b = profile[i], profile[(i+1)%len(profile)]
            length.append(length[-1]+sqrt((a[0]-b[0])**2 + (a[1]-b[1])**2))
        scale = uvscale or self.scale
        circumference = TAU * max(p[1] for p in profile)
        self.rows(rings, close=loop, tex=lambda j,i: (
            i / n * circumference * scale, length[j] * scale))

    def rod(self, start, end, r, n=16, rim=0, tip=None):
        delta = V(end)-V(start)
        L = delta.length
        endr = r if tip is None else tip
        if rim:
            profile = [(0, r-rim), (rim, r), (L-rim, endr), (L, endr-rim)]
        else:
            profile = [(0, r), (L, endr)]
        self.lathe(start, profile, n, delta)


    def tube(self, path, r, normal, n=12, caps=True):
        u = V(normal).normalized()
        path = [V(p) for p in path]
        rings = []
        length = [0.]
        for j, p in enumerate(path):
            axis = (path[min(j+1, len(path)-1)] - path[max(0,j-1)]).normalized()
            v = axis.cross(u).normalized()
            rings.append([p + r*(u*cos(i*TAU/n) + v*sin(i*TAU/n)) for i in range(n)])
            if j:
                length.append(length[-1] + (p-path[j-1]).length)
        self.rows(rings, caps=caps, tex=lambda j,i: (
            i/n*TAU*r*self.scale, length[j]*self.scale))

    def box(self, center, size, bevel=0, orient=None, grain=None):
        a, b, h = [q*.5 for q in size]
        x, y, z = (X, Y, Z) if orient is None else orient
        center = V(center)
        if bevel:
            r = bevel
            profile = [(-h,r*.77), (-h+r,0.), (h-r,0.), (h,r*.77)]
        else:
            profile = [(-h, 0.), (h, 0.)]
        rings = []
        for dz, e in profile:
            sx, sy = a-e, b-e
            k = bevel - e
            pts = [(-sx+k,-sy),(sx-k,-sy),(sx,-sy+k),(sx,sy-k),
                   (sx-k,sy),(-sx+k,sy),(-sx,sy-k),(-sx,-sy+k)] if bevel else [
                   (-sx,-sy),(sx,-sy),(sx,sy),(-sx,sy)]
            rings.append([center+x*dx+y*dy+z*dz for dx,dy in pts])
        tex = None
        if grain is not None:
            perimeter = [0.]
            verts = rings[1]
            for i in range(len(verts)):
                perimeter.append(perimeter[-1]+(verts[i]-verts[(i+1)%len(verts)]).length)
            tex = lambda j,i: (grain*.439 + profile[j][0]*.95, (grain%6+.1)/6+perimeter[i]*.95)
        self.rows(rings, tex=tex)

    def finish(self, pivot=(0,0,0), sharp=32.8):
        mesh = bpy.data.meshes.new(self.name)
        pivot = V(pivot)
        mesh.from_pydata([p-pivot for p in self.verts], [], self.faces)
        mesh.update()
        uv_map = mesh.uv_layers.new(name='Cut stock')
        for idx, coords in enumerate(self.uv):
            uv_map.data[idx].uv = coords
        for poly in mesh.polygons:
            poly.use_smooth = True
        mesh.set_sharp_from_angle(angle=radians(sharp))
        mesh.materials.append(load_material(self.stock))
        obj = bpy.data.objects.new(self.name, mesh)
        bpy.context.collection.objects.link(obj)
        obj.location = pivot
        return obj


# A serviceable mast, with the vane and cup rotor each grouped around a bearing.
# Rotate all r029_Rotor_* meshes together around +Z for in-engine motion,
# and r029_Vane_* about their own pivot. The Desk's kit is static by design.
ARM = radial(.22)
CROSS = radial(.22+pi/2)
VANE = -.329*ARM
SHIELD = .320*ARM
ARM_Z = 1.532


def tripod():
    alloy = Surface('Galvanized legs and riser', ZINC, 2.8)
    iron = Surface('Tripod feet and cast yoke', IRON, 2.7)
    steel = Surface('Leveling heads and tension rods', SATIN)
    brass = Surface('Ferrules and threaded collars', PATINA, 3.1)
    shoes = Surface('Limestone anchor pads', STONE, 2.6)
    # The three splayed legs link to a suspended central bob via tension rods.
    alloy.rod(Z*.245,Z*1.534,.032,24)
    alloy.rod(Z*1.530,Z*1.955,.024,20)
    iron.lathe((0,0,0),[(.228,.037),(.24,.052),(.28,.052),(.289,.037)],16)
    iron.lathe((0,0,0),[(.835,.039),(.852,.064),(.923,.064),(.950,.039)],20)
    brass.rod(.846*Z,.865*Z,.066,20)
    brass.rod(.916*Z,.934*Z,.066,20)
    for i in range(3):
        a = -.72+i*TAU/3
        out, side = radial(a),radial(a+pi/2)
        foot = out*.42
        shoes.box(foot+Z*.024,(.142,.144,.048),.005,(out,side,Z))
        iron.box(foot+.054*Z,(.126,.111,.014),.003,(out,side,Z))
        for sign in (-1,1):
            q = foot+.045*out+.032*side*sign
            steel.rod(q+.060*Z,q+.070*Z,.011,6)
        low,high = foot+.061*Z, .042*out+.895*Z
        d = (high-low).normalized()
        alloy.rod(low,high,.023,16)
        iron.rod(low-.011*d,low+.085*d,.031,14)
        brass.rod(low+.074*d,low+.094*d,.033,14)
        iron.rod(high-.114*d,high,.029,14)
        brass.rod(high-.115*d,high-.093*d,.031,14)
        # A cross-pin and an end cap at each knuckle.
        for h in (high-.026*d,low+.028*d):
            steel.rod(h-.037*side,h+.037*side,.011,8,.002)
        q = low+.211*d
        iron.rod(q-.017*d,q+.017*d,.026,12)
        steel.rod(.256*Z,q,.009,10)
    for part in (alloy,iron,steel,brass,shoes):
        part.finish()


def collector():
    rails = Surface('Photovoltaic bezel and brackets', SATIN)
    cell = Surface('Solar trickle cell', GLASS)
    seams = Surface('Panel isolation strips and backshell', IRON)
    clips = Surface('Contact tabs and glands', PATINA)
    tin = Surface('Instrument cabinet', ZINC)
    # The panel slopes away from the sunward edge, with a shadow gap at its gasket.
    a = radians(54)
    across, rise, front = X, cos(a)*Y+sin(a)*Z, cos(a)*Z-sin(a)*Y
    axes = across, rise, front
    pivot = V((0,-.206,1.154))
    def point(u,v,h=0):
        return pivot + u*across + v*rise + h*front
    seams.box(pivot,(.403,.260,.028),.006,axes)
    cell.box(point(0,0,.014),(.381,.234,.006),.0015,axes)
    for sign in (-1,1):
        rails.box(point(sign*.199,0),(.011,.268,.045),.002,axes)
        rails.box(point(0,sign*.128),(.389,.012,.045),.002,axes)
        # Triangular support rails return to the weatherproof box.
        for corner in (-1,1):
            rails.rod(point(.128*sign,corner*.093,-.013),
                      V((.099*sign,-.042,1.132)),.009,10)
    for j in range(-3,4):
        seams.box(point(j*.0475,0,.0173),(.003,.235,.0014),0,axes)
    for i in range(-2,3):
        if abs(i)<2:
            seams.box(point(0,i*.058,.0173),(.380,.003,.0014),0,axes)
        if i:
            clips.box(point(0,(abs(i)-.5)*.058*(i/abs(i)),.0186),
                      (.009,.029,.0016),0,axes)
    # Individual clipped wafer corners leave a narrow reveal of blue glass.
    wafer = [(-.019,-.027),(.019,-.027),(.022,-.024),(.022,.024),
             (.019,.027),(-.019,.027),(-.022,.024),(-.022,-.024)]
    for i in range(8):
        x=(i-3.5)*.0475
        for j in range(4):
            y=(j-1.5)*.058
            seams.rows([[point(x+u,y+v,h) for u,v in wafer] for h in (.016,.018)])
        rails.box(point(x,0,.0182),(.0015,.232,.0008),0,axes)
    tin.box((0,.058,1.173),(.256,.161,.337),.012)
    seams.box((0,.144,1.173),(.262,.027,.345),.008)
    tin.box((0,.158,1.173),(.232,.014,.31),.005)
    for sign in (-1,1):
        for z in (1.04,1.303):
            rails.rod((sign*.096,.163,z),(sign*.096,.171,z),.009,6)
            clips.box((sign*.125,.128,z),(.020,.055,.042),.004)
    for i in range(4):
        seams.box((0,.166,1.065+i*.018),(.161,.009,.010),.0018)
    # Sized for the slack in a service loop. Both cables terminate in glands.
    for sign in (-1,1):
        x=.075*sign
        path=[V((x,.086,1.01)),V((x,.086,.948))]
        for k in range(7):
            a=k*pi/6
            path.append(V((x,.018+.068*cos(a),.928-.068*sin(a))))
        path.extend([V((x,-.05,.965)),point(x,-.068,-.009)])
        seams.tube(path,.006,X,8)
        clips.rod((x,.086,.983),(x,.086,1.009),.015,8,.002)
    for part in (rails,cell,seams,clips,tin):
        part.finish()


def boom():
    aluminium = Surface('Crosshead and instrument posts', SATIN)
    brackets = Surface('Clamp saddles', IRON)
    bolts = Surface('Mast lock nuts', PATINA)
    middle=Z*ARM_Z
    aluminium.rod(VANE+middle-.025*ARM, SHIELD+middle+.022*ARM,.021,16)
    brackets.box(middle,(.106,.09,.092),.009,(ARM,CROSS,Z))
    for side in (-1,1):
        p = middle+side*.036*ARM
        bolts.rod(p-.054*CROSS,p+.054*CROSS,.011,6)
    for location in (VANE,SHIELD):
        p = location+middle
        brackets.rod(p-.032*Z,p+.041*Z,.029,16)
        aluminium.rod(middle-.144*Z,middle+location*.64,.009,10)
    aluminium.rod(VANE+middle,VANE+1.835*Z,.014,16)
    aluminium.rod(SHIELD+middle, SHIELD+1.652*Z,.018,16)
    for h in (1.376,1.594,1.875):
        bolts.rod(Z*h,Z*(h+.025),.037 if h<1.50 else .029,16)
    for part in (aluminium,brackets,bolts):
        part.finish()


def screen():
    plates = Surface('Spun multi-plate radiation shield', SATIN, 2.6)
    body = Surface('Shaded sensor cage', IRON)
    studs = Surface('Shield studs', PATINA)
    body.rod(SHIELD+1.57*Z,SHIELD+1.804*Z,.044,20)
    for j in range(7):
        z = 1.589+j*.030
        plates.lathe(SHIELD,[(z,.109),(z+.006,.109),(z+.022,.067),
                             (z+.022,.041),(z+.015,.041)],24,loop=True)
    plates.lathe(SHIELD,[(1.795,.112),(1.805,.112),(1.814,.101),
                         (1.822,.069),(1.824,.043)],28)
    for i in range(3):
        q=SHIELD+radial(i*TAU/3)*.058
        studs.rod(q+1.598*Z,q+1.828*Z,.0045,8)
        studs.rod(q+1.818*Z,q+1.832*Z,.008,6)
    for part in (plates,body,studs):
        part.finish()


def vane():
    p = VANE+1.81*Z
    d = radial(1.224)
    wide = radial(1.224+pi/2)
    pivot = Surface('Directional bearing', IRON)
    staff = Surface('Vane spindle and counterbalance', PATINA, 2.7)
    fins = Surface('Vane swallow tail', SATIN)
    enamel = Surface('Vane fired clay nose', CLAY)
    pivot.lathe(VANE,[(1.722,.015),(1.731,.028),(1.761,.028),(1.766,.018)],18)
    staff.rod(p-.048*Z,p+.031*Z,.021,18,.003)
    staff.rod(p-.203*d,p+.229*d,.008,12)
    staff.rod(p-.16*d,p-.106*d,.018,14,.004)
    # All blades lie on a plane spanned by the fore-aft direction and Z.
    # Extrude towards -wide since d cross Z = -wide.
    def blade(surface, loop, half):
        surface.rows([[p+s*d+z*Z-t*wide for s,z in loop] for t in (-half,half)])
    blade(enamel,[(-.251,0),(-.157,-.047),(-.157,.047)],.005)
    blade(fins,[(.065,-.002),(.102,-.023),(.240,-.078),(.215,-.012),(.115,-.002)],.0025)
    blade(fins,[(.065,.002),(.115,.002),(.215,.012),(.240,.078),(.102,.023)],.0025)
    for sign in (-1,1):
        staff.rod(p+.108*d,p+.229*d+.068*Z*sign,.004,8)
    pivot.finish()
    for component in (staff,fins,enamel):
        component.finish(p)


def readout():
    # The back of the service cabinet carries a protected analogue gauge.
    bezel = Surface('Cabinet gauge · copper bezel', PATINA, 2.3)
    dial = Surface('Cabinet gauge · porcelain dial', STONE)
    ticks = Surface('Cabinet gauge · scale and case seal', IRON)
    needle = Surface('Cabinet gauge · indicator', CLAY)
    p = V((0,.165,1.226))
    ticks.rod(p-.004*Y,p+.009*Y,.084,32)
    bezel.lathe(p,[(.006,.082),(.017,.082),(.023,.077),(.023,.069),
                   (.018,.066),(.006,.066)],36,Y,True)
    dial.rod(p+.008*Y,p+.015*Y,.069,32)
    for j in range(25):
        a=radians(225-270*j/24)
        d = -cos(a)*X+sin(a)*Z
        t = sin(a)*X+cos(a)*Z
        major = j%4==0
        ticks.box(p+.016*Y+d*(.052 if major else .055),
                  ((.015 if major else .009),(.004 if major else .0025),.003),
                  0,(d,t,Y))
    a = radians(62)
    d = -cos(a)*X+sin(a)*Z
    t = sin(a)*X+cos(a)*Z
    needle.rows([[p+h*Y+d*u+t*v for u,v in (
        (-.018,-.004),(.048,0),(-.018,.004))] for h in (.014,.021)])
    ticks.rod(p+.015*Y,p+.023*Y,.009,12)
    bezel.rod(p+.022*Y,p+.025*Y,.005,10)
    for part in (bezel,dial,ticks,needle):
        part.finish()


def dial_ring():
    # Mounted to the fixed post below the vane. Copper rose with a cut north flag.
    steel = Surface('Index ring and north flag', SATIN, 2.4)
    band = Surface('Compass rim and cardinal posts', PATINA, 3.3)
    index = Surface('True north arrowhead', CLAY)
    p = VANE+1.640*Z
    band.lathe(p,[(-.008,.126),(.007,.126),(.011,.122),(.011,.115),
                  (-.008,.115)],36,loop=True)
    for j in range(16):
        a=TAU*j/16
        d,t=radial(a),radial(a+pi/2)
        if j%4==0:
            band.rod(p+.01*d,p+.123*d,.004,8)
        steel.box(p+d*(.113 if j%4 else .106)+Z*.010,
                  ((.018 if j%4 else .034),.006,.005),0,(d,t,Z))
    for i in (-1,1):
        steel.rod(p+Y*.131+X*.018*i,p+Y*.131+X*.018*i+Z*.041,.003,8)
        steel.rod(p+Y*.114+X*.018*i,p+Y*.131+X*.018*i,.003,8)
    steel.rod(p+Y*.131+X*.018,p+Y*.131-X*.018+Z*.041,.003,8)
    index.rows([[p+Y*u-X*v+Z*h for u,v in (
        (.048,-.015),(.106,0),(.048,.015))] for h in (-.001,.008)])
    for part in (steel,band,index):
        part.finish()


def loom():
    rubber = Surface('Weatherproof instrument loom', IRON)
    steel = Surface('Wire glands and clips', SATIN)
    for side in (-1,1):
        loc=ARM*side
        path=[loc*.297+Z*1.523, loc*.297+Z*1.489, loc*.245+Z*1.483,
              loc*.178+Z*1.483,loc*.116+Z*1.472,loc*.092+Z*1.454,
              loc*.069+Z*1.422,loc*.069+Z*1.389,loc*.069+Z*1.332]
        rubber.tube(path,.005,CROSS,8)
        steel.rod(loc*.069+Z*1.337,loc*.069+Z*1.362,.012,8,.002)
        rubber.box(loc*.231+Z*1.503,(.014,.015,.055),.002,
                   (ARM,CROSS,Z))
        steel.rod(loc*.224+Z*1.532,loc*.238+Z*1.532,.024,14)
    rubber.finish()
    steel.finish()


def cups():
    bearing = Surface('Cup rotor journal', IRON)
    collar = Surface('Water thrower ring', PATINA)
    outsides = Surface('Rotor burnished copper cups', PATINA, 2.7)
    struts = Surface('Rotor spokes', SATIN)
    p = Z*2.084
    bearing.lathe((0,0,0),[(1.906,.028),(1.917,.043),(1.983,.043),
                           (2.006,.029),(2.013,.014),(2.085,.014)],22)
    collar.rod(1.938*Z,1.966*Z,.046,24,.003)
    struts.lathe(p,[(-.035,.028),(-.023,.036),(.022,.036),(.043,.024),(.047,.012)],20)
    for j in range(3):
        a=TAU*j/3+.26
        d=radial(a)
        wind=radial(a+pi/2)
        center=p+.255*d
        struts.rod(p+.023*d,center-.075*d,.009,10)
        struts.rod(center-.114*d,center-.071*d,.015,12,.003)
        # A hollow shell has a turned lip and a pole closed with a small cap.
        # The opposite side of every cup faces the same circulation direction.
        profile=[(-.079,.012),(-.071,.039),(-.053,.062),(-.026,.076),
                 (.004,.081),(.018,.081),(.024,.084),(.032,.084),(.033,.076),
                 (.006,.075),(-.024,.071),(-.049,.057),(-.065,.036),(-.074,.012)]
        outsides.lathe(center,profile,36,wind)
    bearing.finish()
    collar.finish()
    struts.finish(p)
    outsides.finish(p,sharp=38)


def build():
    tripod()
    collector()
    boom()
    screen()
    readout()
    dial_ring()
    loom()
    vane()
    cups()
