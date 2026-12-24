"""Secondary external elements. All lengths in the same local plan metres as openings."""
from math import ceil,dist
from shapely.geometry import Polygon, LineString, box
from shapely.geometry.polygon import orient
from shapely import union_all
from site_layout import pieces

EASTERN=('xinzhongshi','suzhou','xinjie','zhedong','huizhou','minnan')


def shade_depth(style, high=False):
    return (.86 if style=='suzhou' else .72 if style in EASTERN else .45) if high else (
        1.08 if style in EASTERN else .76)


def roof_edges(scene,faces,cover,limit,house,eave,style,profile=None,trim=.09):
    """Continue each actual slope into its overhang. Clip at limits and all terrace cuts."""
    if not faces:
        return
    depth=(profile or {}).get('eave',shade_depth(style,True))
    free=limit.buffer(-.02).difference(house)
    if free.is_empty:
        return
    gable=len(faces)==2
    occupied=Polygon()
    # Both slopes meet on the same bisector, including inward corners.
    # A constant outward expansion on every edge makes one valley overlap
    # the next slope and leaves an exposed gap at the wall.
    mitres={}
    if not gable:
        for f in faces:
            p,q=f[:2]
            edge=dist(p[:2],q[:2])
            if edge<.001: continue
            vx,vy=(q[1]-p[1])/edge,(p[0]-q[0])/edge
            high=max(f,key=lambda v:v[2])
            if (high[0]-p[0])*vx+(high[1]-p[1])*vy>0:
                vx,vy=-vx,-vy
            for t in (p,q):
                mitres.setdefault(tuple(t[:2]),[]).append((vx,vy))
    for face in faces:
        a,b=face[:2]
        length=dist(a[:2],b[:2])
        if length<.15:
            continue
        ux,uy=(b[0]-a[0])/length,(b[1]-a[1])/length
        top=max(face,key=lambda p:p[2])
        nx,ny=uy,-ux
        if (top[0]-a[0])*nx+(top[1]-a[1])*ny>0:
            nx,ny=-nx,-ny
        run=abs((top[0]-a[0])*nx+(top[1]-a[1])*ny)
        if run<.01:
            continue
        pitch=(top[2]-eave)/run
        def point(t,n):
            return a[0]+ux*t+nx*n,a[1]+uy*t+ny*n
        def height(x,y):
            return eave-((x-a[0])*nx+(y-a[1])*ny)*pitch
        # Mitred hips. Gables have a separate side return below.
        def offset(t):
            normals=mitres.get(tuple(t[:2]),())
            if len(normals)!=2: return 0.
            (i,j),(k,h)=normals
            shift=depth*((i+k)*ux+(j+h)*uy)/max(.01,1+i*k+j*h)
            return min(depth*2,max(-depth*2,shift))
        left,right=offset(a),length+offset(b)
        if right<=left+.001:
            continue
        area=Polygon([point(0,0),point(length,0),point(right,depth),point(left,depth)])
        stripe=area.intersection(free).difference(occupied)
        for p in pieces(stripe,'Polygon'):
            if p.area<.03 or p.distance(LineString([a[:2],b[:2]]))>.002:
                continue
            scene.prism('FlyingEave','roof',p,lambda x,y:height(x,y)-.092,height)
            scene.prism('Soffit','wood',p,lambda x,y:height(x,y)-.137,lambda x,y:height(x,y)-.092)
            for seg in pieces(p.boundary.difference(cover.buffer(.01)),'LineString'):
                for start,end in zip(seg.coords,list(seg.coords)[1:]):
                    if dist(start,end)>.025:
                        scene.beam('EaveNose','frame',(*start,height(*start)+min(trim,.014)),(*end,height(*end)+min(trim,.014)),.04,.18)
            n=max(1,round(length/.19))
            for j in range(n):
                t=length*(j+.5)/n
                for seg in pieces(LineString([point(t,0),point(t,depth)]).intersection(p),'LineString'):
                    start,end=seg.coords[0],seg.coords[-1]
                    if dist(start,end)>.09:
                        scene.beam('EaveTile','tile',(*start,height(*start)+min(trim,.017)),(*end,height(*end)+min(trim,.017)),.025,.022)
            occupied=occupied.union(p)
        if gable:
            for end,peak,sign in [(a,face[3],-1),(b,face[2],1)]:
                extension=min(.06 if style in ('minnan','huizhou') or '海岛' in (profile or {}).get('name','') else .52,depth)
                def side(pt):
                    return pt[0]+sign*ux*extension,pt[1]+sign*uy*extension
                ramp=Polygon([end[:2],peak[:2],side(peak),side(end)]).intersection(free)
                for p in pieces(ramp,'Polygon'):
                    if p.area<.04 or p.distance(cover)>.002:
                        continue
                    scene.prism('Barge','roof',p,lambda x,y:height(x,y)-.115,height)
                    scene.prism('BargeLining','wood',p,lambda x,y:height(x,y)-.158,lambda x,y:height(x,y)-.115)
                    edge=LineString([side(end),side(peak)]).intersection(p)
                    for s in pieces(edge,'LineString'):
                        r,t=s.coords[0],s.coords[-1]
                        scene.beam('Verge','frame',(*r,height(*r)+min(trim,.012)),(*t,height(*t)+min(trim,.012)),.052,.194)


def aperture_zones(entries):
    """Reserve the light and access opening in front of a wall, including adjacent returns."""
    protected = []
    for level in entries:
        for op in level.get('openings',()):
            face=op.get('facade')
            if not face:
                continue
            x,y,u,v=op['at']
            if face=='s': y-=.40
            if face=='n': v+=.40
            if face=='e': u+=.40
            if face=='w': x-=.40
            z=level['elevation']
            protected.append((box(x,y,u,v),z+op.get('sill',0),z+op.get('head',2.1)))
    return protected


def clear_trim(area,protected,bottom,top):
    for aperture,sill,head in protected:
        if head>bottom+.0001 and sill<top-.0001 and area.intersects(aperture):
            area=area.difference(aperture)
    return area


def facade(scene,entries,house,limit,style,faces,eave,regional=False):
    """Group openings into bays using the actual exterior plane. Never relocate a door."""
    free=limit.buffer(-.055,join_style='mitre').difference(house)
    if free.is_empty:
        return
    warm=style in EASTERN
    protected=aperture_zones(entries)
    available=free.buffer(.001)
    # Recessed stone base and a fine sill course mark the entrance level.
    scene.level=0
    for name,depth,lo,hi,material in [('Plinth',.065,0,.32,'trim'),('PlinthCap',.084,.32,.36,'stone')]:
        area=house.buffer(depth,join_style='mitre').intersection(free)
        scene.prism(name,material,clear_trim(area,protected,lo,hi),lo,hi)
    cap_area=union_all([Polygon([v[:2] for v in face]) for face in faces]) if faces else None
    openings=[(i,op) for i,level in enumerate(entries) for op in level['openings'] if op.get('facade')]
    outline=orient(house).exterior.coords
    for a,b in zip(outline,list(outline)[1:]):
        length=dist(a,b)
        if length<1.25:
            continue
        ux,uy=(b[0]-a[0])/length,(b[1]-a[1])/length
        nx,ny=uy,-ux
        def point(s,n):
            return a[0]+ux*s+nx*n,a[1]+uy*s+ny*n
        def panel(kind,mat,left,right,start,end,bottom,top):
            if right-left<.002 or top-bottom<.002:
                return
            p=Polygon([point(left,start),point(right,start),point(right,end),point(left,end)])
            if available.covers(p):
                safe=clear_trim(p,protected,bottom,top)
                if safe.area > .00012:
                    scene.prism(kind,mat,safe,bottom,top)
        bays=[]
        for i,op in openings:
            x,y,u,v=op['at']
            # At an L-return a perpendicular frame can be within the same wall thickness.
            if (op['facade'] in ('n','s') and abs(nx)>.001 or
                    op['facade'] in ('w','e') and abs(ny)>.001):
                continue
            t=((x+u)*.5-a[0])*ux+((y+v)*.5-a[1])*uy
            off=((x+u)*.5-a[0])*nx+((y+v)*.5-a[1])*ny
            if off<-.33 or off>.02 or not 0<t<length:
                continue
            w=max(u-x,v-y)
            l,r=t-w/2,t+w/2
            if l<-.01 or r>length+.01:
                continue
            bays.append((i,l,r,op))
            scene.level=i
            floor=entries[i]['elevation']
            lo=floor+op.get('sill',0)
            high=floor+op.get('head',2.1)
            door=op['type']=='door'
            deep=.20 if door or w>1.55 else .102
            # Insets and side jambs use the clear opening, not its bounding room.
            for edge in (l-.072,r):
                panel('Reveal','frame',edge,edge+.072,0,deep,lo,high)
            panel('Lintel','frame',l-.074,r+.074,0,deep+.028,high,high+.074)
            if not door:
                if lo>=floor+.085:
                    panel('Apron','frame',l-.074,r+.074,0,deep+.04,lo-.085,lo)
                if warm and i and w>=1.35 and high+.23<=floor+entries[i]['height']-.42:
                    # Thin drip, lighter timber soffit and fascia, tied to the actual window.
                    panel('WindowCanopy','frame',l-.16,r+.16,0,.355,high+.165,high+.225)
                    panel('WindowLining','wood',l-.13,r+.13,.205,.33,high+.125,high+.165)
                    panel('WindowDrip','trim',l-.16,r+.16,.33,.355,high+.105,high+.165)
                if w>1.55:
                    panel('Header','wood',l-.08,r+.08,.002,deep+.01,high+.075,high+.155)
            elif i==0:
                for sign in (-1,1):
                    edge=l-.158 if sign<0 else r+.083
                    panel('Portal','wood',edge,edge+.075,0,.18,floor,high+.17)
                panel('Portal','wood',l-.158,r+.158,0,.18,high+.082,high+.17)
        if not bays:
            # Opaque side wing. Keep the corner solid and offset the timber recess
            # from the actual wall. No new openings on a blind facade.
            if regional and warm and 2.1<=length<=3.45 and len(entries)>1:
                # On narrow end walls keep a solid backing, no fictitious windows.
                # Preserve a white margin and continue the vertical reveal over the slab.
                l,r=length*.22,length*.78
                for i,entry in enumerate(entries):
                    scene.level=i
                    z=entry['elevation']
                    top=z+entry['height']
                    if i==len(entries)-1:
                        if cap_area is not None and not cap_area.buffer(.002).covers(LineString([a,b])):
                            continue
                        top-=.30
                    low=z if i else .42
                    if style in ('minnan','huizhou'):
                        w=.10 if style=='minnan' else .065
                        for t in (l,r-w):
                            panel('WingJamb','stone',t,t+w,.001,.047,low+.23,top-.22)
                        for t in (low+.18,top-.25):
                            panel('WingBand','stone',l-.07,r+.07,.001,.084,t,t+.076)
                        if style=='minnan':
                            for t in (l+w,r-w-.046):
                                panel('WingRelief','wood',t,t+.046,.001,.052,low+.26,top-.25)
                    else:
                        panel('WingBack','trim',l,r,.001,.036,low,top)
                        cnt=max(4,round((r-l)/(.168 if style=='suzhou' else .106)))
                        for j in range(cnt):
                            t=l+(j+.5)*(r-l)/cnt
                            panel('WingFin','wood',t-.025,t+.025,.036,.14,low,top)
                        if style=='suzhou':
                            for j in range(1,6):
                                t=low+(top-low)*j/6
                                panel('WingRail','wood',l,r,.068,.105,t,t+.026)
                        panel('WingBand','frame',l-.04,r+.04,.001,.177,low,low+.08)
            elif warm and length>3.45:
                start=min(.85,length*.13)
                end=start+min(length*.23,1.56)
                for i,entry in enumerate(entries):
                    scene.level=i
                    z=entry['elevation']
                    stop=z+entry['height']
                    if i==len(entries)-1:
                        if cap_area is not None and not cap_area.buffer(.002).covers(LineString([a,b])):
                            continue
                        stop-=.285 if faces else .08
                    panel('PierBack','trim',start,end,.001,.04,z,stop)
                    for j in range(int((end-start)/.112)):
                        t=start+.023+j*.112
                        panel('PierFin','wood',t,t+.051,.04,.145,z+.025,stop-.018)
                    panel('PierBand','frame',start-.04,end+.04,.001,.19,z,z+.074)
                    panel('ShadowJoint','frame',.05,length-.05,.001,.116,z+.015,z+.065)
            continue
        primary=any(i==0 and o['type']=='door' for i,_,_,o in bays)
        if primary and warm and (not regional or style in ('xinzhongshi','xinjie','zhedong','suzhou')):
            # A deep two-storey portal, with timber slats on opaque piers only.
            upper=[(l,r) for i,l,r,op in bays if i and op['type']=='window']
            if upper:
                l,r=max(upper,key=lambda pair:pair[1]-pair[0])
                for i,level in enumerate(entries[1:],1):
                    scene.level=i
                    bottom=level['elevation']
                    top_z=bottom+level['height']
                    if faces and i==len(entries)-1:
                        # At the outer edge of a 255 mm fin, the steepest permitted
                        # hip drops 170 mm. Keep the top behind the soffit.
                        gable_end=len(faces)==2 and any(max(abs((p[0]-a[0])*nx+(p[1]-a[1])*ny)
                            for p in pair)<.01 for face in faces for pair in ((face[0],face[3]),(face[1],face[2])))
                        top_z-=.115 if gable_end else .31
                    if cap_area is not None and i==len(entries)-1 and not cap_area.buffer(.01).covers(
                            LineString([point(l,0),point(r,0)])):
                        continue
                    slots=union_all([box(s-.085,-1,t+.085,1) for j,s,t,_ in bays if j==i])
                    zone=LineString([(.06,0),(length-.06,0)]).difference(slots)
                    for seg in pieces(zone,'LineString'):
                        start,end=seg.bounds[0],seg.bounds[2]
                        if end-start<.17 or start>r+1.25 or end<l-1.25:
                            continue
                        if regional and style=='suzhou':
                            # A restrained solid timber reveal alongside the actual dominant bay.
                            start=max(start,l-1.2);end=min(end,r+1.2)
                            if end-start<.21:continue
                            if cap_area is not None and i==len(entries)-1 and not cap_area.buffer(.01).covers(
                                    LineString([point(start,0),point(end,0)])):continue
                        panel('FacadeWood','wood',start,end,0,.075,bottom,top_z)
                        for m in range(int((end-start)/.106)):
                            t=start+.018+.106*m
                            panel('FacadeFins','wood',t,t+.048,.075,.255,bottom+.02,top_z-.02)
                    hi=max((o.get('head',2.1) for j,s,t,o in bays if j==i),default=2.1)
                    lo=min([o.get('sill',0) for j,s,t,o in bays if j==i] or [0])
                    panel('BayHead','wood',l-.08,r+.08,0,.18,bottom+hi+.155,top_z-.12)
                    if lo>.14:
                        panel('BayBase','trim',l-.08,r+.08,0,.15,bottom,bottom+lo-.09)
                    panel('ShadowJoint','frame',.02,length-.02,.001,.28,bottom-.005,bottom+.055)
                if len(faces or [])==2:
                    scene.level=len(entries)
                    for face in faces:
                        for low,high in ((face[0],face[3]),(face[1],face[2])):
                            if max(abs((p[0]-a[0])*nx+(p[1]-a[1])*ny) for p in (low,high))>.01:
                                continue
                            s,t=[(p[0]-a[0])*ux+(p[1]-a[1])*uy for p in (low,high)]
                            n=int(abs(t-s)/.11)
                            for k in range(n):
                                f=(k+.5)/n
                                x=s+(t-s)*f
                                if .08<x<length-.08:
                                    panel('GableFin','wood',x-.027,x+.027,0,.13,eave-.135,eave+f*(high[2]-eave)-.155)
        # Main entrance canopy with a thin metal edge, timber underside and battens.
        for i,l,r,op in bays:
            if regional or i or op['type']!='door':
                continue
            scene.level=0
            close=[(s,t) for j,s,t,o in bays if not j and max(l-t,s-r)<3.2 and t-s>.86]
            left=max(.08,min([l-.65]+[s-.21 for s,t in close]))
            right=min(length-.08,max([r+.65]+[t+.21 for s,t in close]))
            if warm and length>4:
                left=min(left,max(.06,l-3.2));right=max(right,min(length-.06,r+2.2))
            head=max(o.get('head',2.1) for j,s,t,o in bays if j==0 and s<right and t>left)
            z=entries[0]['height']-.07
            if z<head+.38:
                continue
            for d in [min(shade_depth(style),max(.28,(z-head-.23)/.18)),.72,.43,.25]:
                hood=Polygon([point(left,0),point(right,0),point(right,d),point(left,d)])
                if not available.covers(hood) or not clear_trim(hood,protected,z-.18*d-.21,z+.02).equals(hood):
                    continue
                def h(x,y):
                    return z-((x-a[0])*nx+(y-a[1])*ny)*.18
                scene.prism('EntryHood','roof',hood,lambda x,y:h(x,y)-.11,h)
                scene.prism('EntrySoffit','wood',hood,lambda x,y:h(x,y)-.165,lambda x,y:h(x,y)-.11)
                panel('Drip','frame',left,right,d-.035,d,z-.18*d-.19,z-.18*d+.018)
                panel('LightLine','brass',left+.08,right-.08,d-.043,d-.01,z-.18*d-.208,z-.18*d-.19)
                for j in range(1,ceil((right-left)/.34)):
                    t=left+j*.34
                    if t>=right-.025:break
                    scene.beam('HoodSeam','trim',(*point(t,0),z+.012),(*point(t,d),z-.18*d+.012),.023,.025)
                break
        # Stack timber fins on a wall pier common to the upper storeys, between clear openings.
        if primary or not warm or len(entries)<2 or (regional and style not in ('xinzhongshi','xinjie')):
            continue
        spans=LineString([(0,0),(length,0)]).difference(union_all([box(l-.19,-1,r+.19,1) for i,l,r,_ in bays if i]))
        clear=max(pieces(spans,'LineString'),key=lambda s:s.length,default=None)
        if not clear or clear.length<.74:
            continue
        u,_,v,_=clear.bounds
        mid=(u+v)/2
        half=min(1.08,(v-u)/2-.1)
        for i in range(1,len(entries)):
            if i==len(entries)-1 and faces and not cap_area.buffer(.002).covers(
                    LineString([point(mid-half,0),point(mid+half,0)])):
                continue
            scene.level=i
            z=entries[i]['elevation']
            top_z=z+entries[i]['height']-(.246 if faces and i==len(entries)-1 else 0)
            panel('PierBack','trim',mid-half,mid+half,.001,.042,z,top_z-.008)
            for k in range(int(2*half/.105)):
                t=mid-half+.018+k*.105
                panel('PierFin','wood',t,t+.047,0,.156,z+.025,top_z-.028)
            panel('PierBand','frame',mid-half-.018,mid+half+.018,0,.173,z,z+.058)
    scene.level=len(entries)
