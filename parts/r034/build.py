"""Trellis Cedar Planter with Climbing Ivy · CC0-1.0 · Blender +Z up, metres."""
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

SATIN = 'brushed_aluminum'

STONE = 'limestone_coping'

IVY = 'dark_soil_foliage'


def radial(a):
    return X * cos(a) + Y * sin(a)


def frame(axis):
    w = V(axis).normalized()
    u = (Y if abs(w.dot(Y)) < .9 else Z).cross(w).normalized()
    return u, w.cross(u), w


class Surface:
    """Group by assembly, with local-scale UV coordinates for each fabricated part."""
    def __init__(self, name, stock, scale=1.65):
        self.name = 'r034_' + name.replace(' • ', ' ').replace(' ', '_').replace('-', '_')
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


# Cedar fan trellis and a hand-trained ivy canopy. Dimensions in metres.
POST = .673
SPINE = .133
SPRING = 1.707
APEX = 2.041


def trough():
    boards = Surface('Jointed cedar sides', CEDAR)
    rims = Surface('Mitered cap boards', CEDAR)
    feet = Surface('Mortised stone sleepers', STONE, 2)
    iron = Surface('Corner irons and base', IRON)
    fasteners = Surface('Satin cap screws', SATIN, 2.4)
    bail = Surface('Cast copper handles', PATINA, 3.3)
    earth = Surface('Dark drainage bed', 'roof_membrane_slate', 1.9)
    for x in (-.576,0,.576):
        feet.box((x,0,.045),(.161,.564,.09),.009)
    iron.box((0,0,.108),(1.548,.564,.052),.006)
    earth.box((0,0,.295),(1.468,.495,.354),.014)
    for j in range(4):
        z=.176+.095*j
        for sign in (-1,1):
            boards.box((0,sign*.263,z),( .040,.093,1.552),.003,(Y,Z,X),j+sign*2)
            boards.box((sign*.752,0,z),(.040,.093,.493),.003,(-X,Z,Y),j+sign*3)
        for sign in (-1,1):
            for end in (-1,1):
                q=V((sign*.731,end*.288,z))
                fasteners.rod(q,q+Y*end*.011,.009,7)
    for sign in (-1,1):
        rims.box((0,sign*.265,.531),(.084,.048,1.614),.005,(Y,Z,X),sign+3)
        rims.box((sign*.762,0,.531),(.094,.048,.450),.005,(-X,Z,Y),sign)
        for end in (-1,1):
            iron.box((sign*.736,end*.286,.316),(.093,.013,.392),.003)
            iron.box((sign*.777,end*.240,.316),(.013,.094,.392),.003)
        for t in (-1,1):
            q=V((sign*.767,t*.101,.398))
            iron.rod(q,q+X*.022*sign,.033,14,.004)
            bail.rod(q+X*.012*sign,q+X*.039*sign,.014,10)
        path=[]
        for j in range(13):
            a=pi*j/12
            path.append(V((sign*(.797+.030*sin(a)),.101*cos(a),.398-.082*sin(a))))
        bail.tube(path,.012,X,8)
    for part in (boards,rims,feet,iron,fasteners,bail,earth):
        part.finish()


def arch_z(x):
    return APEX-(APEX-SPRING)*(x/POST)**2


def lattice():
    posts = Surface('Split posts and transoms', CEDAR)
    iron = Surface('Steel trellis and arch', IRON, 2.8)
    trim = Surface('Verdigris drip edge and post caps', PATINA, 2.4)
    slats = Surface('Diamond battens', CEDAR)
    for sign in (-1,1):
        p=X*(sign*POST)+Y*SPINE
        posts.box(p+1.078*Z,(.078,.079,1.36),.005,grain=sign)
        iron.box(p+.549*Z,(.088,.089,.168),.004)
        trim.box(p+.638*Z,(.091,.091,.018),.002)
        trim.box(p+1.748*Z,(.118,.122,.042),.004)
        trim.lathe(p,[(1.764,.070),(1.784,.054),(1.825,.019)],4,offset=pi/4)
        iron.rod(p+1.817*Z,p+1.852*Z,.014,12,.004)
    for z in (.625,1.639):
        posts.box((0,SPINE,z),(.060,.056,2*POST),.004,(Y,Z,X),3)
    # Two sets of diagonal battens have separate depths, touching at the crossings.
    for direction in (-1,1):
        y = SPINE+direction*.008
        for j in range(-4,5):
            base=1.132+j*.247
            x0=max(-POST, (.620-base) if direction==1 else (base-1.646))
            x1=min( POST, (1.646-base) if direction==1 else (base-.62))
            if x1<=x0:continue
            a = V((x0,y,base+direction*x0))
            b = V((x1,y,base+direction*x1))
            d = (b-a).normalized()
            if direction==1:
                slats.box((a+b)*.5,(.031,.017,(b-a).length),0,(Y.cross(d),Y,d),j)
            else:
                iron.box((a+b)*.5,(.024,.017,(b-a).length),0,(Y.cross(d),Y,d))
    # Steam-bent bows leave a light open crown above the diamond lattice.
    for target, zoffset, depth, half in ((iron,0,.030,.024),(trim,.027,.036,.006)):
        rings=[]
        for i in range(25):
            x=POST*(i/12-1)
            rings.append([V((x,SPINE+dy,arch_z(x)+dz+zoffset))
                          for dy,dz in ((-depth,-half),(depth,-half),
                                        (depth,half),(-depth,half))])
        target.rows(rings)
    for i in (-3,-2,-1,0,1,2,3):
        x=i*.146
        iron.rod((x,SPINE,1.649),(x,SPINE,arch_z(x)),.008,8)
    for sign in (-1,1):
        path = []
        for j in range(28):
            a = j/27*TAU*1.266
            r = .156-.124*j/27
            path.append((sign*(.243+r*sin(a)),SPINE,1.816-r*cos(a)))
        trim.tube(path,.009,Y,7)
    for x in (-POST,POST):
        for z in (.618,1.637):
            iron.rod((x,SPINE-.055,z),(x,SPINE+.055,z),.011,8)
            trim.rod((x,SPINE-.057,z),(x,SPINE-.042,z),.017,6)
    for part in (posts,iron,trim,slats):
        part.finish()


def lamp():
    # Suspended six-sided garden light on a short arm off the central bow.
    frame = Surface('Hanging lamp ironwork', IRON)
    copper = Surface('Hexagonal lamp roof and shoe', PATINA)
    panes = Surface('Reeded amber panes', 'warm_lantern_glow', 3.8)
    p=V((0,-.026,0))
    frame.rod((0,SPINE,2.036),p+2.036*Z,.015,12)
    frame.rod(p+1.955*Z,p+2.05*Z,.011,12)
    copper.lathe(p,[(1.900,.125),(1.914,.125),(1.978,.025),(1.986,.019)],6)
    panes.lathe(p,[(1.706,.068),(1.908,.095)],6)
    copper.lathe(p,[(1.666,.020),(1.695,.085),(1.717,.085)],6)
    for i in range(6):
        d=radial(i*TAU/6)
        frame.rod(p+1.708*Z+.068*d,p+1.909*Z+.099*d,.0075,6)
    for part in (frame,copper,panes):
        part.finish()


def noise(t):
    # Stable deterministic variation. No external seeds or assets.
    return .5+.5*sin(t*37.294+1.6*sin(t*19.337))


def ivy():
    leaves = Surface('English ivy folded leaves', IVY, 3.5)
    stems = Surface('Trailing vines and petioles', IVY, 2.4)
    # Ten-point outline around a raised midrib. A thin double fan makes the
    # lobes catch light from both sides without relying on alpha textures.
    outline = [(0,0,0),(.31,-.056,.008),(.278,.13,.030),(.520,.248,-.07),
               (.183,.414,.017),(0,1,-.11),(-.183,.414,.017),
               (-.520,.248,-.07),(-.278,.13,.030),(-.31,-.056,.008)]

    def leaf(p, yaw, lift, size, index):
        d = radial(yaw)
        normal = d*cos(lift)+Z*sin(lift)
        tip = d*sin(lift)-Z*cos(lift)
        side = tip.cross(normal).normalized()
        tilt = .72*(noise(index*3.76)-.5)
        tip = tip*cos(tilt)+side*sin(tilt)
        side = tip.cross(normal)
        base = p+size*(d*.352+(.21+.35*noise(index))*Z)
        root = base+size*(tip*.25+normal*.103)
        stems.rod(p,root,.0027,3,tip=.0018)
        wide=.83+.52*noise(index*.77)
        edge = len(leaves.verts)
        for x,y,h in outline:
            leaves.verts.append(base+size*(side*x*wide+tip*y+normal*(h+x*.08*sin(index))))
        leaves.verts.extend((root+normal*size*.012,root-normal*size*.012))
        for j in range(10):
            k = (j+1)%10
            uv = [(.5,.32),(.5+outline[j][0],outline[j][1]),
                              (.5+outline[k][0],outline[k][1])]
            uv = [(u*.32+index*.021,v*.32+index*.052) for u,v in uv]
            leaves.face([edge+10,edge+j,edge+k],uv)
            leaves.face([edge+11,edge+k,edge+j],(uv[0],uv[2],uv[1]))

    def runner(path, seed, step=1, size=.146, back=False):
        rings = []
        last = Y
        for j,p in enumerate(path):
            tangent=(path[min(len(path)-1,j+1)]-path[max(0,j-1)]).normalized()
            axis=last.cross(tangent).normalized()
            last=tangent.cross(axis).normalized()
            r=.008-.005*j/(len(path)-1)
            rings.append([p+r*(axis*cos(k*TAU/5)+last*sin(k*TAU/5)) for k in range(5)])
            if j and j%step==0:
                scale=size*(.80+.50*noise(seed+j*.46))*(1-.36*(j/(len(path)-1))**4)
                for side in (-1,1):
                    index=seed+j*2+side*.52
                    yaw=-pi/2+side*(.6+.72*noise(index*.73))
                    if p.y>.14 or (p.y>-.01 and noise(index*.56)<.34):
                        yaw*=-1
                    if p.x> .58 or p.x<-.58:
                        yaw=-pi/2+side*.53
                    if back:
                        yaw=pi/2+side*(.66+.65*noise(index*.53))
                    lift=.046+1.07*noise(index*2.591)
                    if p.y<-.26:
                        lift=min(.36,lift)
                    leaf(p,yaw,lift,scale,index)
        stems.rows(rings)

    # Each vine rises from the soil and crosses from front to back around a batten.
    climbs = []
    for i,(base,drift,high,n) in enumerate((
        (-.56,.12,1.931,18),(-.28,-.27,1.490,13),
        (.16,.216,1.573,14),(.54,-.055,1.906,18),(-.41,.735,1.810,18))):
        path=[]
        for j in range(n+1):
            t=j/n
            x=base+t*drift+.084*sin(t*11.30+i)
            y=SPINE+.075*sin(t*12.2+1.8*i)-.047
            z=.443+t*(high-.443)
            path.append(V((x,y,z)))
        runner(path,37*i+6)
        climbs.append(path)
    for i,(sx,sz) in enumerate(((0,.80),(3,.62),(4,.40))):
        start=climbs[sx][-1]
        sign=1 if start.x<0 else -1
        path=[start+V((sign*.066*sin(j*.71),-.032*(1-cos(j*.5)),-j*sz/8))
              for j in range(9)]
        runner(path,232+i*10,size=.100)
    # Train another pair up the reverse. The left leader continues over the bow.
    for i,base in enumerate((-.354,.288)):
        xdir = 1 if i else -1
        path=[V((base+xdir*.167*sin(j*.39)+.016*sin(j),.171+.033*sin(j*.71),
                 .438+j*(.086 if i else .094))) for j in range(15)]
        runner(path,281+i*32,size=.140,back=True)
    a=climbs[0][-1]
    path=[a]+[V((a.x+j*.039, a.y+.067*sin(j*.48),
                a.z+.075*sin(j*.32)-max(j-5,0)*.022)) for j in range(1,10)]
    runner(path,356,size=.105)
    # Stems drape over the front lip, each with its own cascading length.
    for i,(x,n) in enumerate(((-.568,8),(-.408,7),(-.066,9),(.261,6),(.555,7))):
        pts=[(-.055,.445),(-.116,.561),(-.183,.626),(-.239,.656),(-.295,.628),
             (-.324,.579),(-.328,.519),(-.322,.427),(-.324,.347),(-.324,.280)]
        path=[V((x+.067*sin(i*1.414+j*.79),y,z+.011*sin(i+j)))
              for j,(y,z) in enumerate(pts[:n+1])]
        runner(path,392+i*31,size=.107)
    # One irregular runner along the shaded end.
    path=[V((.60+.03*sin(j*1.4),.171+.034*sin(j*.73),.432+.074*j))
          for j in range(11)]
    runner(path,563,size=.126,back=True)
    leaves.finish(sharp=27)
    stems.finish()


def build():
    trough()
    lattice()
    lamp()
    ivy()
