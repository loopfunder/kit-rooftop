"""Staved Rainwater Cistern Barrel · CC0-1.0 · Blender +Z up, metres."""
import bpy
from math import cos, sin, sqrt, pi, radians, atan2
from mathutils import Vector as V, Matrix
from kit.lib.materials import load_material

Z = V((0, 0, 1))
X = V((1, 0, 0))
Y = V((0, 1, 0))
TAU = pi * 2
CEDAR = 'weathered_cedar'
IRON = 'cast_iron_dark'
PATINA = 'oxidized_copper'
ZINC = 'galvanized_steel'
SATIN = 'brushed_aluminum'
CLAY = 'terracotta_clay'
STONE = 'limestone_coping'


def radial(a):
    return X * cos(a) + Y * sin(a)


def frame(axis):
    w = V(axis).normalized()
    u = (Y if abs(w.dot(Y)) < .9 else Z).cross(w).normalized()
    return u, w.cross(u), w


class Surface:
    """Group by assembly, with local-scale UV coordinates for each fabricated part."""
    def __init__(self, name, stock, scale=1.65):
        self.name = 'r037_' + name.replace(' • ', ' ').replace(' ', '_').replace('-', '_')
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

    def torus(self, center, R, r, n=28, m=8, axis=Z):
        self.lathe(center, [(r*sin(i*TAU/m), R+r*cos(i*TAU/m)) for i in range(m)],
                   n, axis, True)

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


# The stave profile swells towards the waist. Hoops and brackets follow its taper
# instead of disappearing into or floating above the coopered cedar shell.
BODY = [(.128,.372), (.146,.378), (.345,.418), (.570,.432),
        (.735,.431), (.907,.409), (1.060,.382), (1.070,.378)]
HOOPS = [(.204,.055), (.445,.036), (.795,.036), (1.014,.055)]


def barrel_radius(z):
    for (lo,r0), (hi,r1) in zip(BODY, BODY[1:]):
        if lo <= z <= hi:
            return r0 + (r1-r0)*(z-lo)/(hi-lo)
    return BODY[-1][1]


def cooper():
    timber = Surface('Coopered shell • 24 staves', CEDAR)
    core = Surface('Tight caulking and head gasket', IRON)
    foot = Surface('Cedar bearers', CEDAR)
    shoe = Surface('Rebated stone sleepers', STONE)
    studs = Surface('Square-end carriage bolts', ZINC)
    for i in range(24):
        angle = i*TAU/24
        out, side = radial(angle), radial(angle+pi/2)
        extent = .13095
        rings = []
        for z, r in BODY:
            h = r*extent
            # Two mitred arrises catch the light along every single stave.
            shape = [(-.025,-h*.94),(-.004,-h),(0,-h+.004),
                     (0,h-.004),(-.004,h),(-.025,h*.94)]
            rings.append([out*(r+dr)+side*s+Z*z for dr,s in shape])
        def grain(j,k):
            offset = (-.015, .001, .005, .162, .165, .184, .314)[k]
            return (i*.279+BODY[j][0]*(1.38 + .21*sin(i*7.35)), ((i*i+4*i+3)%7%6)/6+offset)
        timber.rows(rings, tex=grain)
    core.lathe((0,0,0), [(z,r-.011) for z,r in BODY], 32)
    for side in (-1,1):
        x = side*.216
        shoe.box((x,0,.036), (.177,.735,.072), .008)
        foot.box((x,0,.101), (.132,.060,.693), .006, (X,-Z,Y), grain=side+2)
        for j in (-1,1):
            studs.rod((x,j*.345,.100),(x,j*.352,.100),.012,8,.001)

    iron = Surface('Tapered iron hoops', IRON)
    tabs = Surface('Copper scarf joints', PATINA)
    for index, (z, width) in enumerate(HOOPS):
        h = width*.5
        profile = [(z+d,barrel_radius(z+d)+r) for d,r in (
            (-h,.006),(-h+.003,.009),(h-.003,.009),
            (h,.006),(h,-.004),(-h,-.004))]
        iron.lathe((0,0,0),profile,48,loop=True)
        for rot in (0,pi):
            angle = rot + (-.38 if index%2 else -.59)
            d, side = radial(angle), radial(angle+pi/2)
            seat = d*(barrel_radius(z)+.011)+Z*z
            tabs.box(seat,(.084,width*.88,.009),.0018,(side,Z,d))
            for sign in (-1,1):
                c = seat+side*(sign*.027)
                studs.rod(c+d*.004,c+d*.010,.008,8)
    for part in (timber,core,foot,shoe,studs,iron,tabs):
        part.finish()


def lid():
    planks = Surface('Inset head • quartersawn boards', CEDAR)
    edge = Surface('Capped copper edging', PATINA)
    iron = Surface('Lifting bail and ferrules', IRON)
    grip = Surface('Turned cedar hand grip', CEDAR)
    heads = Surface('Bail screws', SATIN)
    edge.lathe((0,0,0),[(1.050,.391),(1.071,.391),(1.076,.386),
                       (1.076,.350),(1.072,.347),(1.050,.347)],56,loop=True)
    # Cut each board to a circular rebate, grain running across the lid.
    for i in range(9):
        y0 = -.35 + i*.70/9 + .0006
        y1 = -.35 + (i+1)*.70/9 - .0006
        rings = []
        for y in (y0,(y1+y0)/2,y1):
            x = sqrt(.352**2-y*y)
            rings.append([V((s*x,y,h)) for s,h in (
                (-1,1.072),(1,1.072),(1,1.057),(-1,1.057))])
        planks.rows(rings, tex=lambda j,k: (
            rings[j][k%4].x + i*.34,
            (i%6)/6 + .022 + j*.050 + (0,0,.015,.015,0)[k]))
    for sign in (-1,1):
        x, y = sign*.112,-.095
        iron.box((x,y,1.075),(.050,.077,.009),.002)
        for s in (-1,1):
            heads.rod((x,y+s*.024,1.079),(x,y+s*.024,1.084),.006,8)
    path = [(-.112,-.095,1.075)]
    for i in range(5):
        a = i*pi/8
        path.append((-.087-.025*cos(a),-.095,1.119+.025*sin(a)))
    for i in range(5):
        a = i*pi/8
        path.append((.087+.025*sin(a),-.095,1.119+.025*cos(a)))
    path.append((.112,-.095,1.075))
    iron.tube(path,.010,Y,10)
    grip.lathe((0,-.095,1.144),[(-.082,.016),(-.078,.020),(-.062,.020),
                                (-.048,.016),(.048,.016),(.062,.020),
                                (.078,.020),(.082,.016)],12,X)
    for part in (planks,edge,iron,grip,heads):
        part.finish()


def leader():
    radial_dir = radial(.705)
    cross = radial(.705+pi/2)
    p = radial_dir*.512
    copper = Surface('Folded copper leader and bell', PATINA, 2.4)
    band = Surface('Leader saddle clamps', IRON)
    steel = Surface('Rain strainer and unions', SATIN)
    bolts = Surface('Hold-down hardware', ZINC)
    # The through pipe takes excess water down to the deck. A pitched bypass
    # feeds the lid through a separate turned compression fitting.
    copper.rod(p+Z*.014,p+Z*1.253,.043,24)
    band.lathe(p,[(0,.078),(.011,.078),(.013,.076),(.013,.052),
                  (.040,.049),(.043,.042)],24)
    for i in range(6):
        q = p+radial(i*TAU/6)*.064
        bolts.rod(q+.012*Z,q+.021*Z,.0075,6)
    for h in (.204,.795):
        band.lathe(p,[(h-.016,.045),(h-.012,.05),(h+.012,.05),
                      (h+.016,.045),(h+.016,.041),(h-.016,.041)],20,loop=True)
        band.rod(radial_dir*(barrel_radius(h)+.003)+h*Z, p+h*Z, .019, 12)
        for s in (-1,1):
            q = p+Z*h+cross*s*.054
            band.box(q,(.026,.016,.027),.002,(cross,-radial_dir,Z))
            bolts.rod(q-.011*radial_dir,q+.011*radial_dir, .0065, 6)
    copper.lathe(p,[(1.221,.064),(1.232,.068),(1.268,.068),(1.286,.081),
                    (1.360,.111),(1.386,.134),(1.394,.138),(1.409,.138),
                    (1.414,.132),(1.414,.123),(1.393,.122),(1.369,.105),
                    (1.291,.073),(1.256,.056),(1.256,.037),(1.221,.037)],28,loop=True)
    band.lathe(p,[(1.212,.050),(1.222,.057),(1.233,.057),(1.236,.05)],24)
    for i in range(-4,5):
        s = .021*i
        length = sqrt(.118**2 - s*s)
        q = p+Y*s+Z*1.384
        steel.rod(q-X*length, q+X*length,.0028,6)
    copper.lathe(p,[(1.123,.045),(1.128,.053),(1.174,.053),(1.181,.045)],20)
    turn = [p+Z*1.154]
    for i in range(7):
        a = i*pi/12
        turn.append(radial_dir*(.249-.060*sin(a))+Z*(1.080+.06*cos(a)))
    turn.append(radial_dir*.189+Z*1.065)
    copper.tube(turn,.025,cross,16)
    steel.rod(radial_dir*.426+Z*1.149,radial_dir*.449+Z*1.151, .035,8,.003)
    band.lathe(radial_dir*.189,[(1.068,.052),(1.081,.052),(1.09,.038),
                                (1.099,.038),(1.099,.021),(1.068,.021)],20,loop=True)
    steel.lathe(radial_dir*.189, [(1.093,.036),(1.105,.036)],8)
    for part in (copper,band,steel,bolts):
        part.finish()


def tap():
    # Verdigris stands in for aged yellow brass in this shared PBR palette.
    brass = Surface('Hose bib • aged copper-alloy casting', PATINA, 3.5)
    seat = Surface('Bib escutcheon and stem packing', IRON)
    thread = Surface('Threaded barbs and valve spindle', SATIN)
    wheel = Surface('Four-spoke terracotta handwheel', CLAY)
    out = radial(-1.32)
    side = radial(-1.32+pi/2)
    base = Z*.332+out*.405
    seat.lathe(base,[(-.015,.064),(.017,.064),(.022,.059),(.023,.048),
                      (.031,.044),(.031,.031),(-.015,.031)],32,out,True)
    for i in range(4):
        a = i*pi/2 + pi/4
        q = base+(side*cos(a)+Z*sin(a))*.052
        thread.rod(q+.020*out, q+.027*out, .006, 6)
    brass.lathe(base,[(.004,.029),(.030,.031),(.035,.040),(.048,.040),(.056,.024),
                      (.080,.024),(.091,.036),(.118,.036),(.134,.024)],20,out)
    brass.rod(base+.036*out,base+.051*out,.043,6,.003)
    elbow = [base+out*.115]
    for i in range(7):
        a = i*pi/12
        elbow.append(base+out*(.143+.035*sin(a))-Z*(.035-.035*cos(a)))
    elbow.append(base+out*.178-Z*.056)
    brass.tube(elbow,.021,side,16)
    tip = base + out*.178
    brass.lathe(tip,[(-.093,.021),(-.089,.025),(-.059,.025),(-.055,.030),
                     (-.048,.030),(-.044,.020),(-.044,.015),(-.093,.015)],20,loop=True)
    for h in (-.085,-.076,-.067):
        thread.lathe(tip,[(h-.002,.024),(h,.027),(h+.002,.024)],18,loop=True)
    hub = base + out*.105
    brass.lathe(hub,[(0,.031),(.040,.031),(.048,.026),(.052,.026)],20)
    seat.rod(hub+.047*Z,hub+.066*Z,.026,8,.003)
    thread.rod(hub+.064*Z,hub+.121*Z,.011,12)
    top = hub+.115*Z
    wheel.torus(top,.066,.009,32,8)
    wheel.rod(top-.011*Z,top+.010*Z,.021,16,.002)
    for i in range(4):
        d = radial(i*pi/2+.28)
        wheel.rod(top+.015*d,top+.066*d,.006,8,tip=.008)
    thread.rod(top+.009*Z,top+.018*Z,.011,6,.002)
    for part in (brass,seat,thread):
        part.finish()
    wheel.finish(top, sharp=52)


def seal():
    # Riveted enamel ground, bright tear-shaped inlay and stepped copper bezel.
    back = Surface('Collector escutcheon', IRON)
    rim = Surface('Reeded seal surround', PATINA, 2.5)
    mark = Surface('Rain inlay and fasteners', SATIN)
    out = radial(-1.32)
    side = radial(-1.32+pi/2)
    p = .430*out+.625*Z
    back.rod(p-.009*out,p+.009*out,.084,28)
    rim.lathe(p,[(.004,.085),(.012,.085),(.015,.081),
                 (.015,.074),(.011,.070),(.004,.070)],28,out,True)
    for angle in (pi/4,3*pi/4,5*pi/4,7*pi/4):
        q = p+.061*(side*cos(angle)+Z*sin(angle))
        mark.rod(q+.008*out,q+.013*out,.0045,6)
    shape = [(0,.046),(-.026,.009)] + [
        (.031*cos(pi+i*pi/10),-.010+.031*sin(pi+i*pi/10)) for i in range(11)
    ] + [(.026,.009)]
    rings = [[p+out*h+(x*side+z*Z)*s for x,z in shape]
             for h,s in ((.008,1.),(.012,1.),(.014,.92))]
    mark.rows(rings)
    back.finish()
    rim.finish()
    mark.finish()


def build():
    cooper()
    seal()
    lid()
    leader()
    tap()
