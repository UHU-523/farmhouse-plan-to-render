"""Measured XYZ meshes for both WebGL and Blender. XY = plan metres, Z = elevation."""
from math import ceil, cos, dist, hypot, isfinite, pi, sin
from itertools import combinations

from shapely import constrained_delaunay_triangles, maximum_inscribed_circle, set_precision, union_all
from shapely.affinity import rotate
from shapely.geometry import LineString, Point, Polygon, box
from shapely.geometry.polygon import orient

from site_layout import pieces, plan_walls, opening_aprons
from scheme_roof import TERRACE_HEIGHT


class Scene:
    def __init__(self, land, angle=0):
        x, y, u, v = land.bounds
        if not land.is_valid or not 0 < land.area or max(u-x, v-y) > 5000:
            raise ValueError('无效或超出住宅建模范围的用地轮廓')
        self.origin = [(x+u)/2, (y+v)/2]
        self.angle = angle
        self.groups = {}
        self.level = -1
        self.warnings = []
        self.trees = []
        self.stats = dict(risers=0, turns=0, voids=0, gates=0, trees=0, doors=0, windows=0, furniture=0)

    def mesh(self, kind, material, vertices, faces):
        key = self.level, kind, material
        group = self.groups.setdefault(key, dict(level=self.level, name=kind, mat=material, v=[], f=[]))
        start = len(group['v'])
        ox, oy = self.origin
        for x, y, z in vertices:
            if not all(isfinite(i) and abs(i) < 10000 for i in (x-ox, y-oy, z)):
                raise ValueError('三维坐标无效')
            group['v'].append([round(x-ox, 6), round(y-oy, 6), round(z, 6)])
        for face in faces:
            for j in range(1, len(face)-1):
                group['f'].append([start+face[i] for i in (0, j, j+1)])
        return group

    def prism(self, name, mat, area, low, high):
        """Extrude even concave rings with holes. Sloped caps share the same XY vertices."""
        for p in pieces(area, 'Polygon'):
            if p.area < 1e-8:
                continue
            p = orient(p)
            xy, ids, sides = [], {}, []
            for ring in [p.exterior, *p.interiors]:
                chain = []
                for q in ring.coords[:-1]:
                    if q not in ids:
                        ids[q] = len(xy)
                        xy.append(q)
                    chain.append(ids[q])
                sides.extend(zip(chain, chain[1:]+chain[:1]))
            n = len(xy)
            verts = [(x, y, z(x, y) if callable(z) else z) for z in (low, high) for x, y in xy]
            faces = [(a, b, b+n, a+n) for a, b in sides if a != b]
            for tri in constrained_delaunay_triangles(p).geoms:
                a, b, c = [ids[q] for q in orient(tri).exterior.coords[:-1]]
                faces.extend([(c, b, a), (a+n, b+n, c+n)])
            self.mesh(name, mat, verts, faces)

    def beam(self, name, mat, a, b, width, height):
        # Vertical-sided beam between two top centre points, including sloped handrails.
        dx, dy = b[0]-a[0], b[1]-a[1]
        length = hypot(dx, dy)
        if length < .0001:
            return
        nx, ny = -dy/length*width/2, dx/length*width/2
        verts = [(x+s*nx, y+s*ny, z-h) for h in (height, 0)
                 for (x,y,z), s in ((a,-1),(b,-1),(b,1),(a,1))]
        self.mesh(name, mat, verts, [(3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)])

    def result(self):
        return dict(meshes=list(self.groups.values()), trees=self.trees, origin=self.origin,
                    angle=self.angle, stats=self.stats, warnings=self.warnings)


def furnishings(scene, entry, slab, walls, z):
    """Footprints come from A-10x. Heights and finishes are illustrative only."""
    occupied = list(walls.geoms) if walls.geom_type=='MultiPolygon' else [walls]
    occupied += [box(*op['at']) for op in entry['openings'] if op['type']=='door']
    if entry.get('stairs'):
        occupied += [box(*entry['stairs'][key]) for key in ('void','arrival') if entry['stairs'].get(key)]
    for item in entry.get('furniture',[]):
        name = item['name']
        shape = box(*item['rect'])
        # Room dimensions round to millimetres. Clip a sub-millimetre wall sliver,
        # but never move a fixture past another fixture, a door, or the stair opening.
        x,y,u,v = shape.bounds
        if min(u-x,v-y) >= .12 and shape.intersects(walls) and not shape.buffer(-.00055).intersects(walls):
            shape = shape.difference(walls)
        if min(u-x,v-y)<.12 or not slab.buffer(.001).covers(shape) or any(
                shape.intersection(obstacle).area>.0001 for obstacle in occupied):
            scene.warnings.append(f'{scene.level+1}层{name}与其他构件冲突，已留空待核')
            continue
        occupied.append(shape)
        def part(material,low,high,rect=shape):
            scene.prism('Furniture',material,rect,z+low,z+high)
        if name in ('床','沙发'):
            part('wood',.06,.26)
            part('stone',.26,.46)
            if name=='床':
                pillows = box(x+.05,y+.08,x+.38,v-.08) if u-x>v-y else box(x+.08,v-.38,u-.08,v-.05)
                part('court',.46,.56,pillows)
            else:
                back = box(x,v-.14,u,v) if u-x>=v-y else box(x,y,x+.14,v)
                part('stone',.46,.84,back.intersection(shape))
        elif name in ('餐桌','茶几','椅'):
            h = {'餐桌':.75,'茶几':.42,'椅':.45}[name]
            for a in (x+.045,u-.045):
                for b in (y+.045,v-.045):
                    part('wood',0,h-.055,box(a-.022,b-.022,a+.022,b+.022))
            part('wood' if name!='椅' else 'stone',h-.055,h)
        elif name in ('储物架','衣柜','冰箱'):
            part('wood' if name!='冰箱' else 'trim',0,1.8 if name!='衣柜' else 2.1)
        elif name in ('马桶','洗手盆','淋浴'):
            part('court',0,{'马桶':.42,'洗手盆':.82,'淋浴':.045}[name])
        else:
            part('wood',0,.79)
            part('stone',.79,.85)
            if name in ('灶台','洗涤'):
                part('frame' if name=='灶台' else 'trim',.85,.86,shape.buffer(-.085,join_style='mitre'))
        scene.stats['furniture']+=1


def opening(scene, op, index, z):
    x, y, u, v = op['at']
    cx, cy = (x+u)/2, (y+v)/2
    horizontal = u-x > v-y
    w, thick = max(u-x, v-y), min(u-x, v-y)
    low, high = z+op.get('sill',0), z+op.get('head',2.1)
    door = op['type'] == 'door'
    if w <= .12 or thick <= 0 or high-low <= .12:
        raise ValueError('门窗尺寸待核')
    name = ('Door' if door else 'Window') + str(index)
    scene.stats['doors' if door else 'windows'] += 1

    def part(kind, mat, a, b, lo, hi, depth, shift=0):
        shape = box(cx+a, cy+shift-depth/2, cx+b, cy+shift+depth/2) if horizontal else (
            box(cx+shift-depth/2, cy+a, cx+shift+depth/2, cy+b))
        scene.prism(kind, mat, shape, lo, hi)

    t, half = .04, w/2
    depth = min(.115, thick)
    for a in (-half, half-t):
        part(name,'frame',a,a+t,low,high,depth)
    part(name,'frame',-half+t,half-t,high-t,high,depth)
    inner = half-t
    if not door:
        part(name,'frame',-inner,inner,low,low+t,depth)
        part('Pane','glass',-inner,inner,low+t,high-t,.012)
        # Read the drawing's pane count when present. Legacy plans keep width-based spacing.
        declared = op.get('lights')
        panes = declared if type(declared) is int and 1 <= declared <= 8 else max(1, min(8, ceil(w / 1.3)))
        if op.get('tier') == '庭景落地窗':
            scene.stats['garden_windows'] = scene.stats.get('garden_windows', 0) + 1
        for i in range(1, panes):
            p = -inner + 2 * inner * i / panes
            part('Mullion','frame',p-.016,p+.016,low+t,high-t,.052)
        part('Sill','stone',-half,half,low-.028,low,thick)
        # 落地窗/低窗台外窗：室内侧 1.10m 高通高防护栏板（与 2D 立面、材质相互一致）
        if op.get('guard_m'):
            guard_height = float(op['guard_m'])
            inward = {'s': (0, 1), 'n': (0, -1), 'e': (-1, 0), 'w': (1, 0)}.get(op.get('facade'), (0, 0))
            offset = .075
            if horizontal:
                line_y = cy + inward[1] * offset
                guard(scene, (x, line_y, z), (u, line_y, z), guard_height)
            else:
                line_x = cx + inward[0] * offset
                guard(scene, (line_x, y, z), (line_x, v, z), guard_height)
        if op.get('lattice'):
            # 苏式：深色木格栅窗芯（二维立面对应格栅线）
            for fraction in (-0.5, 0.0, 0.5):
                u = inner * fraction
                part('Lattice', 'wood', u - .014, u + .014, low + t, high - t, .052)
            for fraction in (0.35, 0.68):
                level = low + t + (high - low - 2 * t) * fraction
                part('Lattice', 'wood', -inner, inner, level - .014, level + .014, .052)
        if op.get('arch'):
            # 欧式：窗内上部半圆石质拱券分格，不改变已核定的矩形洞口尺寸。
            radius = min(half - .12, (high - low) * .28)
            if radius > .12:
                outer, inner_radius = radius + .045, max(radius - .045, .04)
                zc = high - radius - .04
                count, verts = 12, []
                for k in range(count + 1):
                    angle = pi * k / count
                    cs, sn = cos(angle), sin(angle)
                    for r, side in ((outer, -.05), (outer, .05), (inner_radius, -.05), (inner_radius, .05)):
                        if horizontal:
                            verts.append((cx + r * cs, cy + side, zc + r * sn))
                        else:
                            verts.append((cx + side, cy + r * cs, zc + r * sn))
                faces = []
                for k in range(count):
                    a, b = 4 * k, 4 * (k + 1)
                    faces += [(a + 2, a, b, b + 2), (b + 3, b + 1, a + 1, a + 3),
                              (a, a + 1, b + 1, b), (a + 3, a + 2, b + 2, b + 3)]
                if not horizontal:
                    faces = [tuple(reversed(face)) for face in faces]
                scene.mesh('Arch', 'stone', verts, faces)
    elif op.get('operation') == 'sliding':
        if op.get('glazed'):
            # 阳台/露台/阳光房：玻璃推拉门（两扇错开，玻璃心 + 边框与拉手）。
            for a,b,s in [(-inner,.025,-1),(-.025,inner,1)]:
                part('SlidingFrame','frame',a,b,low+.012,low+.06,.036,s*.021)
                part('SlidingFrame','frame',a,b,high-t-.05,high-t,.036,s*.021)
                part('SlidingGlass','glass',a,b,low+.06,high-t-.05,.014,s*.021)
                part('Pull','brass',-s*.057-.01,-s*.057+.01,low+.83,low+1.13,.012,s*.044)
        else:
            for a,b,s in [(-inner,.025,-1),(-.025,inner,1)]:
                part('Sliding','wood',a,b,low+.012,high-t,.032,s*.021)
                part('Pull','brass',-s*.057-.01,-s*.057+.01,low+.83,low+1.13,.012,s*.044)
    else:
        # Closed leaf, lock opposite the drawn hinge. Plan overlay shows its swept arc.
        sign = 1 if op.get('hinge') in ('W','S') else -1
        side = 1 if op.get('opens') in ('N','E') else -1
        part('Leaf','wood',-inner,inner,low+.01,high-t,.04)
        latch = (inner-.085)*sign
        part('Pull','brass',latch-.012,latch+.012,low+.88,low+1.12,.032,side*.036)


def guard(scene, a, b, height=1.15):
    x,y,z = a
    u,v,h = b
    n = max(1, ceil(dist(a,b)/1.05))
    if n > 250:
        raise ValueError('栏板长度异常')
    scene.beam('Guard','glass',(x,y,z+height-.045),(u,v,h+height-.045),.016,height-.075)
    scene.beam('Rail','frame',(x,y,z+height),(u,v,h+height),.045,.045)
    for k in range(n+1):
        t = k/n
        px, py, pz = x+t*(u-x), y+t*(v-y), z+t*(h-z)
        scene.prism('Post','frame',box(px-.015,py-.015,px+.015,py+.015),pz,pz+height)


def stairs(scene, s, z, height, last):
    if not s or not s.get('flights'):
        return
    first, second = s['flights']
    axis = 0 if s['axis'] == 'x' else 1
    def point(a, b, h):
        return (a,b,h) if axis == 0 else (b,a,h)
    # The landing remains a solid floor. Fence only the exposed void edges, never the arrival.
    if scene.level:
        bounds = box(*s['void']).bounds
        a, b = bounds[axis], bounds[axis+2]
        left, right = bounds[1-axis], bounds[3-axis]
        for edge in (left-.022, right+.022):
            guard(scene,point(a,edge,z),point(b,edge,z))
        if last:
            guard(scene,point(a-.022,left,z),point(a-.022,first[3-axis]+.05,z))
    if last or not s.get('has_up', True):
        return
    count = int(s['risers'])
    if not 4 <= count <= 80 or abs(s['rise']*count-height) > .003:
        raise ValueError('梯段级数与层高不符')
    info = s.get('flight_data') or [dict(risers=count//2,first=0),dict(risers=count-count//2,first=count//2)]
    if len(info)!=2 or sum(int(q['risers']) for q in info)!=count or info[0]['first'] or info[1]['first']!=info[0]['risers']:
        raise ValueError('楼梯分段不闭合')
    rise = height/count
    mid = z + info[0]['risers']*rise
    scene.prism('Landing','stone',box(*s['turn']),mid-.15,mid)
    scene.stats['turns'] += 1
    for j, (rect, data) in enumerate(zip((first,second),info)):
        a, b = rect[axis], rect[axis+2]
        left, right = rect[1-axis], rect[3-axis]
        positive = data.get('up', 'S' if j else 'N') in ('N','E')
        if not positive:
            a,b = b,a
        n = int(data['risers'])
        if n < 2 or abs(abs(a-b) - (n-1)*s['tread']) > .003:
            raise ValueError('楼梯踏面与平面尺寸不符')
        run = (b-a)/(n-1)
        h = z+data['first']*rise
        edge = right+.018 if j==0 else left-.018
        for i in range(n):
            pos, top = a+run*i, h+rise*(i+1)
            scene.beam('Riser','stone',point(pos,left,top),point(pos,right,top),.028,rise+.012)
            if i < n-1:
                ends = [point(t,l,top) for t,l in ((pos,left),(pos+run,left),(pos+run,right),(pos,right))]
                if (axis==1) == (run>0):
                    ends.reverse()
                lower = [(x,y,h+rise*(i+((x,y)[axis]-pos)/run)-.004) for x,y,_ in ends]
                scene.mesh('Step','stone',lower+ends,
                           [(3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)])
                scene.beam('Nosing','wood',point(pos,left,top+.002),point(pos,right,top+.002),.035,.02)
        # Continuous sloping underside connects both platforms, with no floating steps.
        scene.beam('Flight','stone',point(a,(left+right)/2,h),point(b,(left+right)/2,h+(n-1)*rise),right-left,.12)
        guard(scene, point(a,edge,h+rise), point(b,edge,h+n*rise),.95)
        scene.stats['risers'] += n


def fence_band(land, width=.22):
    return land.difference(land.buffer(-width,join_style='mitre'))


def preview_fence(site, buildings, k):
    """Geometry-only legacy PDF: never guess landscaping or a street opening."""
    def polygon(points):
        return Polygon([(x/k,y/k) for x,y in points])
    land=polygon(site['outline_pt'])
    if not land.is_valid:
        return []
    scene=Scene(land)
    outlines=[polygon(b['outline_pt']) for b in buildings if len(b.get('outline_pt',()))>=3]
    fence=fence_band(land).difference(union_all([p for p in outlines if p.is_valid]))
    scene.prism('Boundary','court',fence,0,1.68)
    scene.prism('Coping','frame',fence,1.68,1.75)
    return list(scene.groups.values())


def bamboo(scene,x,y,r):
    """One bounded grove in the same clear planting envelope used for shrubs."""
    for i in range(9):
        t=i*2.4
        scale=(.21+.036*i)*r
        a,b=x+scale*cos(t),y+scale*sin(t)
        h=min(4.9,r*(3.2+(i%4)*.45))
        stem=Point(a,b).buffer(.022,quad_segs=2)
        scene.prism('Bamboo','leaf',stem,-.025,h)
        for k in range(1,9):
            z=h*k/9
            scene.prism('Bamboo','sage',Point(a,b).buffer(.027,quad_segs=2),z,z+.018)
            if k<4:
                continue
            phase=t+k*2.37
            length=r*.26
            c,d=a+length*cos(phase),b+length*sin(phase)
            scene.beam('Bamboo','sage',(a,b,z),(c,d,z+.24),.011,.012)
            for j in range(7):
                u=phase+.46*(j-3)
                size=r*(.13+.023*(j%3))
                dx,dy=size*cos(u),size*sin(u)
                v=z+.24+.04*(j%3)
                leaves=[(c,d,z+.24),(c+dx*.42-dy*.1,d+dy*.4+dx*.1,v),
                        (c+dx,d+dy,v-.09),(c+dx*.42+dy*.1,d+dy*.4-dx*.1,v)]
                scene.mesh('Bamboo','sage' if j%3==0 else 'leaf',leaves,[(0,1,2,3),(3,2,1,0)])


def screens(scene,outline,solid,limit,z,h):
    """Render a finish on uninterrupted wall only. Never bridge openings or project past the limit."""
    free=limit.buffer(-.01).difference(outline)
    options=[]
    for edge in pieces(outline.exterior.intersection(solid.buffer(.001)), 'LineString'):
        for p,q in zip(edge.coords,list(edge.coords)[1:]):
            length=dist(p,q)
            if length < 1.24:
                continue
            ux,uy=(q[0]-p[0])/length,(q[1]-p[1])/length
            for sign in (-1,1):
                dx,dy=uy*sign,-ux*sign
                def point(t,n):
                    return (p[0]+ux*t+dx*n,p[1]+uy*t+dy*n)
                mid=length/2
                span=min(length-.32,2.15)
                bounds=Polygon([point(mid+k*span/2,n) for k,n in [(-1,.001),(1,.001),(1,.044),(-1,.044)]])
                if not free.buffer(.0001).covers(bounds):
                    continue
                strips=[]
                for j in range(int(span/.105)):
                    start=mid-span/2+.02+j*.105
                    strips.append(Polygon([point(start+k,n) for k,n in [(0,0),(.042,0),(.042,.04),(0,.04)]]))
                options.append((span-.3*dy,strips))
    if options:
        for strip in max(options,key=lambda row:row[0])[1]:
            scene.prism('TimberScreen','wood',strip,z+.07,z+h-.08)


def moon_gate_wall(scene, x, y, horizontal=True):
    """苏式独立园墙：圆形月洞门 + 两侧带方形漏窗的粉墙（构件为方案示意）。"""
    half, thick, height = 1.60, .11, 2.25
    ring_r, ring_z = .78, 1.15
    wing_in = .82

    def prism(name, mat, x0, y0, x1, y1, z0, z1):
        if x1 - x0 > .01 and y1 - y0 > .01:
            scene.prism(name, mat, box(x0, y0, x1, y1), z0, z1)

    for side in (-1, 1):
        a, b = sorted((side * wing_in, side * half))
        h0, h1 = 1.00, 1.58
        if horizontal:
            xa, xb = x + a, x + b
            hole0, hole1 = (xa + xb) / 2 - .21, (xa + xb) / 2 + .21
            prism('MoongateWall', 'wall', xa, y - thick, xb, y + thick, 0, h0)
            prism('MoongateWall', 'wall', xa, y - thick, xb, y + thick, h1, height)
            prism('MoongateWall', 'wall', xa, y - thick, hole0, y + thick, h0, h1)
            prism('MoongateWall', 'wall', hole1, y - thick, xb, y + thick, h0, h1)
            for fraction in (.25, .5, .75):
                xb_ = hole0 + (hole1 - hole0) * fraction
                prism('LeakyWindow', 'wood', xb_ - .012, y - .025, xb_ + .012, y + .025, h0, h1)
            prism('LeakyWindow', 'wood', hole0, y - .025, hole1, y + .025, (h0 + h1) / 2 - .012,
                  (h0 + h1) / 2 + .012)
            prism('MoongateCap', 'trim', xa - .02, y - thick - .04, xb + .02, y + thick + .04, height, height + .10)
        else:
            ya, yb = y + a, y + b
            hole0, hole1 = (ya + yb) / 2 - .21, (ya + yb) / 2 + .21
            prism('MoongateWall', 'wall', x - thick, ya, x + thick, yb, 0, h0)
            prism('MoongateWall', 'wall', x - thick, ya, x + thick, yb, h1, height)
            prism('MoongateWall', 'wall', x - thick, ya, x + thick, hole0, h0, h1)
            prism('MoongateWall', 'wall', x - thick, hole1, x + thick, yb, h0, h1)
            for fraction in (.25, .5, .75):
                yb_ = hole0 + (hole1 - hole0) * fraction
                prism('LeakyWindow', 'wood', x - .025, yb_ - .012, x + .025, yb_ + .012, h0, h1)
            prism('LeakyWindow', 'wood', x - .025, hole0, x + .025, hole1, (h0 + h1) / 2 - .012,
                  (h0 + h1) / 2 + .012)
            prism('MoongateCap', 'trim', x - thick - .04, ya - .02, x + thick + .04, yb + .02, height, height + .10)
    segments, depth = 28, .09
    r_in, r_out = ring_r - .045, ring_r + .045
    verts = []
    for k in range(segments + 1):
        angle = 2 * pi * k / segments
        cs, sn = cos(angle), sin(angle)
        for radius, side in ((r_out, -depth / 2), (r_out, depth / 2),
                             (r_in, -depth / 2), (r_in, depth / 2)):
            if horizontal:
                verts.append((x + radius * cs, y + side, ring_z + radius * sn))
            else:
                verts.append((x + side, y + radius * cs, ring_z + radius * sn))
    faces = []
    for k in range(segments):
        a, b = 4 * k, 4 * (k + 1)
        faces += [(a + 2, a, b, b + 2), (b + 3, b + 1, a + 1, a + 3),
                  (a, a + 1, b + 1, b), (a + 3, a + 2, b + 2, b + 3)]
    if not horizontal:
        faces = [tuple(reversed(face)) for face in faces]
    scene.mesh('MoonGate', 'trim', verts, faces)


def suzhou_garden(scene, clear, reserve):
    """在可用院落中预留一组苏式园林构件：月洞门景墙、漏窗与湖石；空间不足则跳过。"""
    spots = sorted(pieces(clear, 'Polygon'), key=lambda p: p.area, reverse=True)
    for part in spots:
        if part.area < 3.2:
            continue
        circle = maximum_inscribed_circle(part, tolerance=.06)
        x0,y0,x1,y1=part.bounds
        probes=[circle.coords[0]]
        # The widest pocket is often too short for the wall. Also try
        # the centre lines of the longer strips with the same setbacks.
        for i in range(1,10):
            for j in range(1,10):
                probes.append((x0+(x1-x0)*i/10,y0+(y1-y0)*j/10))
        safe=part.buffer(-.04)
        for (x,y),horizontal in ((p,h) for p in probes for h in (True,False)):
            footprint = (box(x - 1.64, y - .16, x + 1.64, y + .16) if horizontal
                         else box(x - .16, y - 1.64, x + .16, y + 1.64))
            if not safe.covers(footprint):
                continue
            moon_gate_wall(scene, x, y, horizontal)
            reserve = reserve.difference(footprint.buffer(.30, quad_segs=4))
            remaining = max(pieces(reserve, 'Polygon'), key=lambda p: p.area, default=None)
            if remaining is not None and remaining.area > .8:
                rock_circle = maximum_inscribed_circle(remaining, tolerance=.05)
                rx, ry = rock_circle.coords[0]
                radius = min(.62, rock_circle.length * .82)
                if radius >= .32:
                    mound(scene, 'Rockery', 'stone', rx, ry, radius, max(1.0, radius * 2.0), -.03, 3)
                    reserve = reserve.difference(Point(rx, ry).buffer(radius + .22, quad_segs=5))
            return reserve
    return reserve


def landscape(scene, land, house, site, garden, style='', wall_height=1.75, openings=()):
    """Reserve all traffic first. Only use site plan routes for fence openings."""
    def poly(points):
        return Polygon(points) if points else Polygon()

    lanes = [poly(site.get(key)) for key in ('paving_outline','secondary_path')]
    lanes.extend(poly(p) for p in site.get('unit_paths') or [])
    drives = [poly(p) for p in site.get('driveway') or []]
    stalls = [box(*p['rect']) for p in site.get('parking') or []]
    paths, cars = union_all(lanes), union_all(drives+stalls)
    routes = paths.union(cars)
    if not paths.is_empty and paths.intersection(cars).area > .001:
        scene.warnings.append('人车通道重叠，需复核')
    if site.get('parking_requested',0) > len(stalls):
        scene.warnings.append('车位数量未满足，需调整总平面')
    if not site.get('paving_outline'):
        scene.warnings.append('缺少通至红线的主路，院门待定')
    # Exterior face is the measured parcel edge, caps never project beyond it.
    margin = site.get('boundary_fit') or {}
    thickness = .12 if isinstance(margin,dict) and margin.get('allowance_m') == .12 else .22
    shell = fence_band(land, thickness)
    if house.intersection(shell).area > .0001:
        scene.warnings.append('贴界建筑与围墙相交，已避让建筑，墙段衔接待核')
    gaps = shell.intersection(routes.buffer(.04, join_style='mitre'))
    gates = union_all([q for q in pieces(gaps,'Polygon') if q.distance(land.boundary) < .0001])
    # Recut just beyond the clipped edge. Reusing a coincident, oblique edge
    # in difference can leave a near-zero strip which extrudes across the gate.
    # 0.01 mm is below drawing precision. The outside face stays on the parcel.
    opening_cut = gates.buffer(.00001, join_style='mitre')
    fence = shell.difference(opening_cut).difference(house)
    try:
        scale = float(wall_height) / 1.75
    except (TypeError, ValueError):
        scale = 1.0
    scale = min(2.6 / 1.75, max(.6 / 1.75, scale))
    scene.prism('Boundary','court',fence,-.035*scale,1.68*scale)
    scene.prism('Coping','frame',fence,1.68*scale,1.75*scale)
    scene.stats.update(gates=len(pieces(gates,'Polygon')), fence_m2=round(fence.area,5))
    if not routes.is_empty and fence.intersection(routes).area > .0001:
        scene.warnings.append('通道未接通红线，需核对院门位置')
    if not gates.is_empty:
        scene.warnings.append('院门按入户门方向试排，接路条件待核' if site.get('approach_inferred')
                              else '人车开口按总平通路预留，接路条件待核')
    # Dark-capped entrance returns flank the route without occupying it.
    returns = gates.buffer(.18,join_style='mitre').intersection(fence)
    scene.prism('GateCheek','wood',returns,1.75*scale,1.97*scale)
    scene.prism('GateCap','frame',returns,1.97*scale,2.04*scale)
    free = land.difference(house).difference(fence)
    walking = paths.intersection(free)
    driving = cars.intersection(free).difference(walking)
    patio = union_all([poly(z['outline']) for z in (garden or {}).get('zones',[]) if z['name']=='活动晾晒'])
    patio = patio.intersection(free).difference(routes)
    walk = union_all([Polygon(z['outline'],z.get('holes',[])) for z in (garden or {}).get('zones',[])
                      if z['name']=='庭院步道']).intersection(free).difference(routes.union(patio))
    if garden and garden.get('access_status')=='pending':
        scene.warnings.append('院落活动空间与人行路衔接待复核')
    scene.stats['garden_walk_m2'] = round(walk.area,2)
    scene.stats['patio_m2'] = round(patio.area,2)
    scene.prism('GardenWalk','stone',walk,-.05,-.004)
    scene.prism('Pedestrian','stone',walking,-.05,-.004)
    scene.prism('Drive','pave',driving,-.05,-.007)
    scene.prism('Patio','stone',patio,-.05,-.009)
    for paving in (walking, driving, patio, walk):
        if paving.is_empty:
            continue
        # Inlaid stone border and stagger-free granite paving joints, all clipped to the path.
        inset = set_precision(paving,.000001).buffer(-.075,join_style='mitre')
        scene.prism('Edging','trim',paving.difference(inset),-.015,-.003)
        x,y,u,v = paving.bounds
        if max(u-x,v-y) < 60:
            lines = [LineString([(t,y),(t,v)]) for t in (x+k*.9 for k in range(1,ceil((u-x)/.9)))]
            lines += [LineString([(x,t),(u,t)]) for t in (y+k*.6 for k in range(1,ceil((v-y)/.6)))]
            seams = union_all([q.buffer(.004,cap_style='flat') for q in lines]).intersection(inset)
            scene.prism('Joints','trim',seams,-.012,-.002)
    for stall in stalls:
        mark = stall.buffer(-.07,join_style='mitre').difference(stall.buffer(-.115,join_style='mitre'))
        scene.prism('Bay','court',mark.intersection(driving),-.009,-.001)
    green = free.difference(routes.union(patio).union(walk))
    scene.prism('Garden','grass' if garden else 'pave',green,-.06,-.018)
    if not garden:
        return
    zone = Polygon(garden['outline'],garden.get('holes',[]))
    clear = green.intersection(zone).buffer(-.14,quad_segs=2).difference(house.buffer(.48,quad_segs=2))
    # Fit by actual crown envelope. Choose asymmetric groups, leaving open grass and useful patio.
    clear = clear.difference(opening_aprons(openings))
    for i, tree in enumerate(garden.get('trees',[]),1):
        x, y = tree['at']
        radius = tree['radius_m']
        trunk = Point(x,y)
        if not .1 < radius <= 10 or not clear.buffer(.001).covers(trunk.buffer(radius)):
            scene.warnings.append(f'院树 {i} 冠幅与实测净空冲突，未放置')
            continue
        scene.trees.append([round(x-scene.origin[0],5),round(y-scene.origin[1],5),round(radius/1.39,5)])
        scene.stats['trees'] += 1
        # Flush stone tree well and a low planting ring; never on the footpath.
        bed = trunk.buffer(radius*.60,quad_segs=10)
        scene.prism('TreeRing','trim',bed.difference(bed.buffer(-.055)),-.022,.048)
        scene.prism('TreeMulch','wood',bed.buffer(-.055),-.022,.014)
        for j in range(5):
            phase = j*2*pi/5 + i*.47
            shrub(scene,x+radius*.40*cos(phase),y+radius*.40*sin(phase),radius*.12,j+i)
        clear = clear.difference(trunk.buffer(radius+.18,quad_segs=8))
    reserve = clear
    if style == 'suzhou':
        reserve = suzhou_garden(scene, clear, reserve)
    count = min(4, int(clear.area/24)+1)
    planted_bamboo = False
    for i in range(count+1):
        largest = max(pieces(reserve,'Polygon'), key=lambda p:p.area, default=None)
        if largest is None or largest.area < .6:
            break
        circle = maximum_inscribed_circle(largest,tolerance=.065)
        x,y = circle.coords[0]
        radius = min(circle.length*.94, 1.85 if i==0 else 1.48)
        if radius < .41:
            break
        if i == 1 and radius > .89:
            # Dry stone garden and raked gravel give the reflecting-pool composition without a water pit.
            r = radius*.81
            bed = box(x-r,y-r*.58,x+r,y+r*.58)
            scene.prism('DryGarden','frame',bed,-.02,.065)
            scene.prism('Gravel','stone',bed.buffer(-.09,join_style='mitre'),.065,.075)
            for k in range(-3,4):
                scene.beam('Rake','pave',(x-r+.11,y+k*r*.111,.079),(x+r-.11,y+k*r*.111,.079),.014,.006)
            for dx,dy,s in [(-.35,0,.37),(.03,.15,.19),(.49,-.16,.23)]:
                mound(scene,'Rock','trim',x+dx*r,y+dy*r,r*s,s*1.65,.075,dx*2)
        elif i>0 and radius >= .56 and not planted_bamboo:
            bamboo(scene,x,y,radius)
            planted_bamboo = True
        elif radius >= .86 and 'trees' not in garden:
            scene.trees.append([round(x-scene.origin[0],5),round(y-scene.origin[1],5),round(radius/1.39,5)])
            scene.stats['trees'] += 1
        else:
            shrub(scene,x,y,radius*.79,i)
        reserve = reserve.difference(Point(x,y).buffer(radius+.22,quad_segs=6))
    # Plant in small drifts beside the path rather than filling the centre of the garden.
    border = reserve.intersection(routes.union(patio).union(walk).buffer(1.55,quad_segs=3))
    for i in range(min(16, int(border.area*1.6))):
        part = max(pieces(border,'Polygon'),key=lambda p:p.area, default=None)
        if part is None or part.area < .16:
            break
        circle = maximum_inscribed_circle(part,tolerance=.045)
        x,y = circle.coords[0]
        r = min(.49-.06*(i%3),circle.length*.91)
        if r < .18:
            break
        shrub(scene,x,y,r,i)
        border = border.difference(Point(x,y).buffer(r+.06,quad_segs=4))


def mound(scene,name,mat,x,y,r,h,z,seed):
    # Irregular rings for clipped boxwood and garden stones; all offsets stay within r.
    n=10
    verts,faces=[],[]
    for j,(scale,t) in enumerate(((.7,0),(1,.39),(.81,.78),(.35,1))):
        for i in range(n):
            a = 2*pi*i/n+seed*1.42
            d = scale*r*(.92+.07*sin(i*8+j*.5+seed))
            verts.append((x+d*cos(a),y+d*sin(a),z+t*h*(1+.08*cos(i*3.5+seed))))
            if j:
                b=(j-1)*n
                k=(i+1)%n
                faces.append((b+i,b+k,b+n+k,b+n+i))
    faces.extend([tuple(reversed(range(n))),tuple(range(3*n,4*n))])
    scene.mesh(name,mat,verts,faces)


def shrub(scene,x,y,r,i):
    for k,(dx,dy,size) in enumerate(((0,.21,.76),(-.47,-.26,.42),(.43,-.28,.46))):
        mound(scene,'Shrub','leaf' if (i+k)%3 else 'sage',x+r*dx,y+r*dy,r*size,r*size*1.44,-.02,i+k)


def roof_mesh(scene, faces, cover, eave, trim=.09):
    if not faces:
        scene.prism('RoofSlab','trim',cover,eave-.15,eave)
        return
    regions = [Polygon([p[:2] for p in face]) for face in faces]
    tol=max(.0001,cover.area*1e-6)
    if (any(not p.is_valid for p in regions) or abs(sum(p.area for p in regions)-cover.area)>tol
            or union_all(regions).symmetric_difference(cover).area>tol):
        raise ValueError('屋面与顶层封闭范围不一致，请按当前方案重新生成屋面。')
    ridges = set()
    for face in faces:
        a,b = face[:2]
        dx,dy = b[0]-a[0], b[1]-a[1]
        length = hypot(dx,dy)
        if length < 1e-6:
            raise ValueError('无效屋面边')
        def normal(x,y):
            return ((y-a[1])*dx-(x-a[0])*dy)/length
        top = max(face,key=lambda p:p[2])
        pitch = (top[2]-a[2])/normal(*top[:2])
        def height(x,y):
            return a[2]+normal(x,y)*pitch
        poly = Polygon([p[:2] for p in face])
        scene.prism('Roof','roof',poly,lambda x,y: height(x,y)-.105,height)
        scene.beam('Fascia','frame',a,b,.075,.17)
        for c,d in zip(face,face[1:]+face[:1]):
            key = tuple(sorted((tuple(c),tuple(d))))
            if max(c[2],d[2]) > eave+.002 and key not in ridges:
                ridges.add(key)
                scene.beam('Ridge','trim',(*c[:2],c[2]+min(trim,.046)),(*d[:2],d[2]+min(trim,.046)),.102,.083)
        # Fine charcoal tile ribs clipped to the true slope, including valleys and terrace notches.
        ux,uy=dx/length,dy/length
        tvals=[(x-a[0])*ux+(y-a[1])*uy for x,y,_ in face]
        run = max(dist(a[:2],p[:2]) for p in face)+.01
        n = min(160, ceil((max(tvals)-min(tvals))/.19))
        for j in range(n):
            t = min(tvals)+(max(tvals)-min(tvals))*(j+.5)/n
            x,y=a[0]+ux*t,a[1]+uy*t
            line=LineString([(x+uy*run,y-ux*run),(x-uy*run,y+ux*run)])
            for seg in pieces(line.intersection(poly),'LineString'):
                if seg.length > .05:
                    scene.beam('Tile','tile',*((p,q,height(p,q)+min(trim,.016)) for p,q in (seg.coords[0],seg.coords[-1])),.026,.019)
    if len(faces)==2:
        for b in faces[0][2:4]:
            # Gable ends are inset from the surveyed face, not solid boxes across the attic.
            for face in faces:
                c = face[0] if list(face[3]) == list(b) else face[1]
                dx,dy=c[0]-b[0],c[1]-b[1]
                inside = (cover.centroid.x-b[0],cover.centroid.y-b[1])
                sign = 1 if dx*inside[1]-dy*inside[0]>0 else -1
                strip = LineString([b[:2],c[:2]]).buffer(sign*.14,single_sided=True).intersection(cover)
                scene.prism('Gable','wall',strip,eave-.13,
                            lambda x,y:b[2]-.105+(c[2]-b[2])*((x-b[0])*dx+(y-b[1])*dy)/(dx*dx+dy*dy))


def ridge_pair(faces, ridge):
    """Return the two ridge endpoints for a gable roof (None if not a clean two-point ridge)."""
    if not faces or ridge is None:
        return None
    tops = {(round(p[0], 3), round(p[1], 3)) for face in faces for p in face
            if abs(p[2] - ridge) <= .02}
    if len(tops) != 2:
        return None
    return max(combinations(tops, 2), key=lambda pair: dist(pair[0], pair[1]))


def style_roof_features(scene, faces, cover, eave, ridge, style, trim=.58):
    from regional_design import crown_components
    details=list(crown_components(faces,cover,eave,ridge,style,trim))
    if style in ('minnan','huizhou') and faces and not details:
        scene.warnings.append('屋面形状或限高不支持本案的脊饰或山墙，已省略该构件')
    for part in details:
        scene.beam(*part)


def european_details(scene, entries, floor_heights, limit, style):
    """欧式：分层石材檐口线脚 + 墙角隅石（尺寸/位置为示意，不替代结构）。"""
    if style != 'european':
        return
    from scheme_facade import aperture_zones, clear_trim
    protected = aperture_zones(entries)
    for i,(entry, floor_height) in enumerate(zip(entries, floor_heights)):
        scene.level = i
        outline = Polygon(entry.get('outline') or [])
        if outline.is_empty:
            continue
        z, height = float(entry.get('elevation') or 0), float(floor_height)
        band = outline.buffer(.10, join_style='mitre').difference(outline)
        if limit is not None:
            band = band.intersection(limit)
        band = clear_trim(band, protected, z+height-.22, z+height-.06)
        if not band.is_empty:
            scene.prism('Cornice', 'stone', band, z + height - .22, z + height - .06)
        x0, y0, x1, y1 = outline.bounds
        if outline.symmetric_difference(box(x0, y0, x1, y1)).area > .02:
            continue
        rows = 4
        row_height = height / rows
        for row in range(rows):
            size = .28 if row % 2 == 0 else .18
            for cx, cy in ((x0, y0), (x0, y1), (x1, y0), (x1, y1)):
                bx0, bx1 = ((cx - .025, cx + size) if cx == x0 else (cx - size, cx + .025))
                by0, by1 = ((cy - .025, cy + size) if cy == y0 else (cy - size, cy + .025))
                block = box(bx0, by0, bx1, by1)
                if limit is not None:
                    block = block.intersection(limit)
                block = clear_trim(block, protected, z + row * row_height + .015,
                                   z + (row + 1) * row_height - .015)
                if block.area > .02:
                    scene.prism('Quoin', 'stone', block, z + row * row_height + .015,
                                z + (row + 1) * row_height - .015)


def build_scene(emb, levels):
    from scheme_roof import slope_roof
    entries = emb['levels']
    if not 1 <= len(entries) <= 12 or len(levels) != len(entries):
        raise ValueError('楼层数据缺失')
    site = emb.get('site_plan') or {}
    style = emb.get('style_key') or ''
    layered = emb.get('facade_mode','layered')=='layered'
    frame = site.get('frame') or {}
    land = Polygon(emb['land_outline'])
    angle = frame.get('angle_deg',0)
    exact = emb.get('scene_version') == 2
    if exact:
        # SurveyPen transforms the whole sheet, not just the red line. Use its inverse once.
        boundary = Polygon(emb['survey_land'])
        if frame:
            boundary = rotate(boundary,-angle,origin=frame['origin'])
        if land.hausdorff_distance(boundary) > .001:
            raise ValueError('测绘红线与平面坐标不一致')
        land = boundary
    scene = Scene(land,angle)
    house = Polygon(entries[0]['outline'])
    if not exact:
        scene.warnings.append('旧图缺少坐标框架及通路，围墙及内墙需复核，请重新出图')
    if not land.buffer(.001).covers(house):
        if exact:
            raise ValueError('建筑越出用地红线，暂停建模')
        scene.warnings.append('旧图建筑与红线不匹配，暂停绘制围墙')
    else:
        wall_height = emb.get('courtyard_wall_height_m')
        if wall_height in (None, ''):
            wall_height = 1.75
        landscape(scene,land,house,site,emb.get('garden'),style,wall_height=wall_height,
                  openings=entries[0].get('openings',()))
    top = Polygon(entries[-1]['outline'])
    terraces = emb.get('terraces')
    if terraces is None:
        terraces = [[r['x'],r['y'],r['x']+r['w'],r['y']+r['d']] for r in entries[-1].get('rooms',[])
                    if '露台' in (r.get('name') or '') and '阳台' not in r['name']]
    terrace = union_all([box(*r) for r in terraces]).intersection(top)
    cover = top.difference(terrace)
    lights = []
    previous = None
    for i,(entry,lv) in enumerate(zip(entries,levels)):
        scene.level = i
        last = i == len(entries)-1
        outline = Polygon(entry['outline'])
        z = entry['elevation']
        h = entry.get('height') or emb['floor_height_m'][i]
        lv['elevation'] = z
        lv['height'] = h
        for r in entry.get('rooms', []):
            if r.get('use') not in ('living','dining','bedroom','study'):
                continue
            x,y = r['x']+r['w']/2, r['y']+r['d']/2
            if outline.contains(Point(x,y)):
                lights.append([x-scene.origin[0],y-scene.origin[1],z+h-.57])
        s = entry.get('stairs')
        slab = outline
        if s and s.get('flights'):
            if 'void' not in s:
                s['void'] = union_all([box(*r) for r in [*s['flights'],s['turn']]]).bounds
            if i and s.get('has_down',True):
                void = box(*s['void'])
                if previous is None or previous.symmetric_difference(void).area > .003:
                    raise ValueError('上下梯段或楼板洞口错位')
                slab = slab.difference(void)
                scene.stats['voids'] += 1
            previous = box(*s['void'])
            stairs(scene,s,z,h,last)
            lv['stairs'].update(has_up=not last,has_down=i>0,void=s['void'],steps=s['risers'])
        elif len(entries)>1:
            scene.warnings.append(f'{i+1}层缺少可复算的楼梯，未补画')
            previous = None
        scene.prism('Slab','stone',slab,z-.15,z)
        level = dict(shell=entry.get('shell',outline.bounds),auxiliary=entry.get('auxiliary',[]),
                     room_extension=entry.get('room_extension'))
        floor = dict(walls=entry.get('walls',[]),openings=entry['openings'],passages=entry.get('passages',[]))
        cut = plan_walls(level,floor,outline)
        if not layered and i and exact and site.get('limit'):
            screens(scene,outline,cut.difference(terrace),land.intersection(Polygon(site['limit'])),z,h)
        furnishings(scene,entry,slab,cut,z)
        lv['wall_rings'] = [[list(r.coords) for r in [p.exterior,*p.interiors]] for p in pieces(cut,'Polygon')]
        if last and not terrace.is_empty:
            # Solid parapet along exposed deck edges, cap included in the finished height.
            skin = terrace.difference(top.buffer(-.3,join_style='mitre'))
            scene.prism('TerraceWall','wall',skin,z,z+TERRACE_HEIGHT-.05)
            scene.prism('TerraceCap','frame',skin,z+TERRACE_HEIGHT-.05,z+TERRACE_HEIGHT)
        else:
            skin = Polygon()
        limit = h-.15
        heights = {0,limit}
        for j,op in enumerate(floor['openings']):
            low,high = op.get('sill',0),op.get('head',2.1)
            if not 0 <= low < high <= limit+.0001:
                raise ValueError('洞口标高与楼板相交')
            if not skin.is_empty and skin.covers(box(*op['at']).centroid):
                scene.warnings.append('露台外侧开窗与敞开要求冲突，需复核')
                continue
            heights.update([low,high])
            opening(scene,op,j,z)
        breaks = sorted(heights)
        for a,b in zip(breaks,breaks[1:]):
            band = plan_walls(level,floor,outline,height=(a+b)/2).difference(skin)
            scene.prism('Wall','wall',band,z+a,z+b)
        if last:
            scene.prism('Ceiling','stone',cover,z+h-.15,z+h-.105)
    scene.level = len(entries)
    eave,ridge = emb['eave_m'],emb.get('ridge_m')
    faces = emb.get('roof_faces')
    if faces and cover.geom_type=='Polygon':
        polygons = [Polygon([p[:2] for p in face]) for face in faces]
        if (any(not p.is_valid for p in polygons) or
                union_all(polygons).symmetric_difference(cover).area > max(.0001,cover.area*1e-6)
                or abs(sum(p.area for p in polygons)-cover.area)>max(.0001,cover.area*1e-6)):
            scene.warnings.append('原屋面投影错位，已按顶层封闭范围重算，需复核原图')
            faces = None
    if faces is None and ridge and ridge > eave+.01 and cover.geom_type=='Polygon':
        try:
            faces = slope_roof(cover,eave,ridge)['faces']
        except (ArithmeticError,IndexError,KeyError,RuntimeError,ValueError):
            faces = []
    if not faces and ridge and ridge > eave+.01:
        scene.warnings.append('坡屋面缺少可核对的坡面，暂示顶板')
    policy=emb.get('roof_policy') or {}
    trim=max(0.,min(.60,policy.get('trim_m',.58)))
    twin=policy.get('kind')=='twin' and len(faces)==4
    parts=(faces[:2],faces[2:]) if twin else (faces,)
    for pair in parts:
        module=union_all([Polygon([p[:2] for p in f]) for f in pair]) if twin else cover
        roof_mesh(scene,pair,module,eave,trim)
    # Styling only, kept separate from the roof surface and the statutory footprint.
    if exact and layered and site.get('limit'):
        from scheme_facade import facade,roof_edges
        limit=Polygon(site['limit']).intersection(land)
        from regional_design import entry_design, place_entry, PROFILES
        profile=emb.get('regional')
        if profile:
            _,family,depth,depth_high,_,_=PROFILES[style]
            if profile.get('entry') in {p[1] for p in PROFILES.values()}:
                family=profile['entry']
            profile=dict(entry=family,depth=max(.30,min(1.38,float(profile.get('depth',depth)))),
                         eave=max(.30,min(.98,float(profile.get('eave',depth_high)))),name=str(profile.get('name') or ''))
            porch=entry_design(profile,entries[0],house,limit)
            if porch and emb.get('entry_design'):
                place_entry(scene,porch)
            elif emb.get('entry_design'):
                scene.warnings.append('门廊轮廓与当前可建范围不符，已暂停绘制')
        facade(scene,entries,house,limit,style,faces,eave,profile)
        for pair in parts:
            roof_edges(scene,pair,cover,limit,house,eave,style,profile,trim)
    elif exact and faces and site.get('limit'):
        free = Polygon(site['limit']).intersection(land).buffer(-.02).difference(house)
        if not free.is_empty:
            brim = cover.buffer(.38,join_style='mitre').intersection(free)
            soffit = cover.buffer(.32,join_style='mitre').intersection(free)
            scene.prism('NeoEave','frame',brim,eave-.17,eave-.015)
            scene.prism('NeoEave','wood',soffit,eave-.187,eave-.17)
            lip = cover.buffer(.42,join_style='mitre').intersection(free).difference(brim)
            scene.prism('NeoEave','trim',lip,eave-.155,eave+.01)
    style_roof_features(scene, faces, cover, eave, ridge, style, trim)
    if style == 'european':
        style_limit = land.intersection(Polygon(site['limit'])) if site.get('limit') else land
        european_details(scene, entries, emb.get('floor_height_m') or [], style_limit, style)
    out=scene.result()
    out.update(lights=lights, exact=exact, floors=len(entries), eave=eave, ridge=ridge, site_span=max(
        land.bounds[2]-land.bounds[0],land.bounds[3]-land.bounds[1]))
    return out
