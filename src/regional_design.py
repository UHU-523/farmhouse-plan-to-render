"""Regional composition priors. Manually annotated precedents, not measured plans.
Only positive evidence is used. Unknown features are not negative examples.
"""
from math import exp, log1p
from shapely.geometry import Point, Polygon
from arch_style import style_key

TRAITS=('侧翼分体','院落围合','檐廊过渡','退台层次','厅院联系')
# A single site is counted once even when it has several buildings.
CASES=(
    ('泉州南安 · 蔡氏古民居','https://www.quanzhou.gov.cn/lyb/lswh/zdww/201609/t20160913_372290.htm',
     ('minnan',),(0,1),'正身与护厝，多进院落'),
    ('东阳 · 卢宅肃雍堂','https://www.zjskw.gov.cn/art/2022/1/24/art_1229556968_44767.html',
     ('xinjie','zhedong'),(0,1),'轴线进深与东西厢房'),
    ('苏州 · 有熊文旅公寓','https://www.archdaily.cn/cn/886576/su-zhou-you-xiong-wen-lu-gong-yu-bluejian-zhu-she-ji-shi-wu-suo',
     ('suzhou',),(1,4),'多进院落与公共空间相接，改造案例'),
    ('宁波 · 四栋坊宅','https://www.archdaily.cn/cn/994155/si-dong-fang-zhai-fei-chang-jian-zhu',
     ('zhedong','suzhou','xinzhongshi'),(0,2,4),'廊廊相对宅的两翼、底层敞廊与水院'),
    ('浙江海盐 · 青莲庭','https://www.archdaily.cn/cn/955335/qing-lian-ting-qi-yue-he-zuo-she',
     ('xinjie','suzhou'),(0,1,4),'主宅、餐厅与书斋围院，餐厅望向草坪'),
    ('莫干山 · Hidden Valley House','https://www.archdaily.com/885491/hidden-vally-su-architects',
     ('xinjie','xinzhongshi'),(0,1,4),'狭窄场地分解体块，三院以园路相连'),
    ('安徽黟县 · 屏山村两户民居研究','https://www.mdpi.com/2075-5309/15/9/1488',
     ('huizhou',),(1,4),'厅堂与院落是高频生活场所，两户为同一研究组'),
    ('J+X · 设计师自宅 X CUBE','https://www.archdaily.cn/cn/970204/she-ji-shi-zi-zhai-x-cube-j-plus-x',
     ('modern','xinzhongshi'),(2,3,1),'连廊、顶层退台与角部天井'),
    ('ARCHSTUDIO · Courtyard Villa','https://www.archdaily.com/921809/courtyard-villa-archstudio',
     ('modern','xinzhongshi'),(0,4),'多向分体，以透明厅连接庭园'),
)
# A regional design prior comes from the brief, not from a legal threshold.
# name, entrance canopy family, target canopy depth, upper eave, wing length, target features
PROFILES={
 'minnan':('闽南 · 正身与护厝','石框门廊',1.18,.42,.76,(1,1,1,0,0)),
 'huizhou':('徽州 · 院墙与门楼','叠涩门楼',.74,.30,.52,(0,1,0,0,1)),
 'suzhou':('苏式 · 园廊与侧院','花格檐廊',1.38,.88,.58,(1,1,1,0,1)),
 'xinjie':('江南 · 连排山面','木构披檐',1.12,.74,.66,(1,0,1,0,1)),
 'zhedong':('浙东 · 石基深檐','叠檐挑梁',1.30,.92,.72,(1,0,1,0,0)),
 'xinzhongshi':('新中式 · 山面与退台','深框挑檐',1.16,.80,.48,(1,0,1,1,1)),
 'modern':('现代乡土 · 悬挑与露台','水平遮阳架',1.22,.40,.44,(0,0,1,1,1)),
 'european':('欧式 · 对称门廊','山花门廊',1.04,.48,.56,(1,1,1,0,0)),
}
AUTO=('随地域推荐','因地制宜','当地风貌','自动推荐')
REGIONS=(('泉州 晋江 厦门 漳州 南安 石狮 惠安','minnan'),('黄山 黟县 歙县 绩溪 婺源 徽州','huizhou'),
         ('苏州 昆山 太仓 常熟 吴江','suzhou'),('宁波 绍兴 台州','zhedong'),('浙江 温州 杭州 海盐 湖州 金华','xinjie'))


def resolve(project):
    request=str(project.get('style') or '').strip()
    area=' '.join(str(project.get(k) or '') for k in ('province','city','county','district','town','address'))
    local=next((key for words,key in REGIONS if any(w in area for w in words.split())),None)
    auto=request in AUTO
    key=(local or 'xinzhongshi') if auto else style_key(request)
    name,entry,depth,eave,wing,prior=PROFILES[key]
    reason=('根据项目所在地推荐' if local else '当地案例不足，暂用新中式') if auto else '按所选风格'
    if not auto and local and local!=key:
        reason+='，另可对照'+PROFILES[local][0].split(' · ')[0]+'风貌'
    if key=='xinjie' and ('温州' in area or '浙南' in request):
        if '洞头' in area or '海岛石厝' in request:
            name,entry,depth,eave,wing='浙南海岛 · 硬山石厝','石框门廊',.76,.34,.56
        elif any(w in area+request for w in ('泰顺','文成','山地')):
            name,entry,depth,eave,wing='浙南山地 · 深檐披屋','叠檐挑梁',1.38,.98,.66
        else:
            name='浙南 · 水乡连檐'
        reason+='，需核实村庄风貌分区'
    return dict(key=key,name=name,entry=entry,depth=depth,eave=eave,wing=wing,reason=reason,
                cases=[n for n,_,keys,_,_ in CASES if key in keys])


def fit(key, rows=CASES):
    # Pairwise logistic loss: remove exactly one documented trait per contrast.
    # A prior prevents a single building from dictating the whole design.
    p=PROFILES[key][-1]
    n=[sum(i in tags for _,_,keys,tags,_ in rows if key in keys) for i in range(len(TRAITS))]
    w=[.30+.32*v for v in p]
    base=w.copy()
    losses=[]
    for _ in range(3):
        for _ in range(12):
            w=[v+.32*(n[i]/(1+exp(v))-.32*(v-base[i])) for i,v in enumerate(w)]
        losses.append(round(sum(n[i]*log1p(exp(-v))+.16*(v-base[i])**2 for i,v in enumerate(w)),6))
    return [x/sum(w) for x in w],losses,n


RANK={k:fit(k) for k in PROFILES}


def composition(layout, profile):
    summary=layout['summary']
    area=max(1,summary['footprint_m2'])
    masses=summary['masses']
    wing=min(1.,sum(p['area_m2'] for p in masses[1:])/(area*.17))
    step=min(1.,summary['area_levels'][-1]['terrace_m2']/(area*.1))
    poly=Polygon(layout['geometry']['footprint'])
    # Open-sided courts and two-wing recesses score higher than an undifferentiated block.
    recess=min(1.,max(0.,poly.envelope.area-poly.area)/(.12*area))
    # Distinguish a single three-sided court from two unused corner scraps.
    from site_layout import pieces
    gaps=list(pieces(poly.envelope.difference(poly),'Polygon'))
    pocket=max((g.area for g in gaps if g.boundary.intersection(poly.envelope.boundary).length
                <=max(g.bounds[2]-g.bounds[0],g.bounds[3]-g.bounds[1])+.002 and not g.buffer(-.6).is_empty),default=0.)
    court=min(1.,.50*recess+.50*min(1.,pocket/(.10*area)))
    part=Polygon(layout['geometry']['limit'])
    ground=layout['levels'][0]
    clearance=glazing=0.
    for op in ground['openings']:
        if not op.get('facade'): continue
        x,y,u,v=op['at']
        pt=Point((x+u)/2,(y+v)/2)
        gap=max(0.,part.boundary.distance(pt)-.15)
        if op['type']=='door' and op.get('access_role')!='secondary':
            clearance=max(clearance,min(1.,gap/profile['depth']))
        elif op['type']=='window' and isinstance(op.get('room'),int):
            r=ground['rooms'][op['room']]
            if r['name'] in ('客厅','餐厅','起居室','客餐厅','堂屋'):
                glazing=max(glazing,min(1.,gap/2)*min(1.,max(u-x,v-y)/2.1))
    values=(wing,court,clearance,step,glazing)
    weights,losses,n=RANK[profile['key']]
    ratio=sum(a*b for a,b in zip(values,weights))
    return dict(profile,score=round(100*ratio,1),traits=dict(zip(TRAITS,[round(x,3) for x in values])),
                weights=dict(zip(TRAITS,[round(x,4) for x in weights])),pairs=sum(n))


if __name__=='__main__':
    for k,(_,loss,n) in RANK.items():
        print(k,sum(n),'pairs',loss)
        if sum(n): assert loss[-1]<loss[0]

def entry_design(profile, floor, house, limit):
    """Fit a high, column-free entrance canopy to the real doorway.
    Returns one local envelope for the elevations and the WebGL/Blender meshes.
    """
    from shapely.geometry import box
    main=next((op for op in floor['openings'] if op['type']=='door' and op.get('facade')
               and op.get('access_role')!='secondary'),None)
    if not main: return None
    face=main['facade']
    axis=int(face in 'ew')
    outward=1 if face in 'ne' else -1
    at=main['at']
    edge=at[1-axis+(2 if outward>0 else 0)]
    center=(at[axis]+at[axis+2])/2
    width=at[axis+2]-at[axis]
    line=house.exterior.coords
    candidates=[]
    for p,q in zip(line,list(line)[1:]):
        if max(abs(k[1-axis]-edge) for k in (p,q))>.004: continue
        l,r=sorted((p[axis],q[axis]))
        if l<=center<=r: candidates.append((l,r))
    if not candidates: return None
    l,r=max(candidates,key=lambda pair:pair[1]-pair[0])
    label=profile['entry']
    reach={'叠涩门楼':1.45,'山花门廊':1.95,'石框门廊':2.65,'深框挑檐':3.35,
           '花格檐廊':8.0,'木构披檐':4.6,'叠檐挑梁':5.5,'水平遮阳架':4.0}[label]
    available=limit.buffer(-.045).difference(house).buffer(.001)
    z=floor['height']-.135
    for half in (reach,1.6,width/2+.28):
        a,b=max(l+.08,center-half),min(r-.08,center+half)
        if a>=center-width/2 or b<=center+width/2: continue
        head=max(o.get('head',2.1) for o in floor['openings'] if o.get('facade')==face
                 and o['at'][axis]<b and o['at'][axis+2]>a)
        bottom=max(head+.16,2.35)
        if z-bottom<.39: continue
        for d in (profile['depth'],min(.72,profile['depth']),.39):
            end=edge+outward*d
            area=box(a,edge,b,end) if axis==0 else box(edge,a,end,b)
            if not available.covers(area): continue
            return dict(face=face,axis=axis,edge=edge,outward=outward,left=a,right=b,depth=d,
                        center=center,width=width,top=z,bottom=bottom,label=label)
    return None


def canopy_parts(c):
    """U is along the facade, V is outward. All elements remain above the entry route."""
    if not c: return
    a,b,z,base,d,label=(c[k] for k in ('left','right','top','bottom','depth','label'))
    span=b-a
    mid=(a+b)/2
    h=z-base
    def part(name,mat,l,r,y,v,low,high):
        return (name,mat,l,r,y,v,low,high)
    def band(name,mat,x,y,low,high,inset=0):
        return part(name,mat,a+inset,b-inset,x,y,low,high)
    pediment=label in ('石框门廊','山花门廊','叠涩门楼')
    if pediment:
        # Two pitched halves meet on the centre of the gatehouse.
        rise=min(h*.56,span*(.136 if label=='山花门廊' else .092))
        for l,r,lo,hi in ((a,mid,z-rise,z),(mid,b,z,z-rise)):
            yield part('EntryHood','roof',l,r,0,d,(lo-.085,hi-.085),(lo,hi))
            yield part('PortalGable','stone' if label=='山花门廊' else 'wood',
                       l,r,d-.115,d-.058,z-rise-.094,(lo-.085,hi-.085))
        yield band('EntrySoffit','wood',0,d-.02,z-rise-.132,z-rise-.094)
        if label=='叠涩门楼':
            for j in range(3):
                top=z-rise-.132-j*.036
                yield band('CorbelCourse','trim' if j!=1 else 'stone',0,d-.065*(j+1),top-.036,top,.085*(j+1))
        elif label=='石框门廊':
            yield band('StoneArchitrave','stone',0,d-.076,base,z-rise-.132,.12)
            for frac in (.13,.27,.73,.87):
                x=a+frac*span
                yield part('RedBrickKey','wood',x-.055,x+.055,d-.077,d-.025,base,z-rise-.132)
        else:
            yield band('PedimentCourse','stone',0,d-.04,z-rise-.20,z-rise-.132,.04)
        return
    if label=='水平遮阳架':
        yield band('EntryHood','trim',0,d*.62,z-.13,z)
        yield band('EntrySoffit','wood',0,d*.62,z-.15,z-.13)
        yield band('ShadeRim','frame',d-.055,d,z-.16,z)
        n=max(2,round(span/.20))
        for j in range(n+1):
            x=a+.035+(span-.07)*j/n
            yield part('BriseSoleil','frame',x-.024,x+.024,d*.62,d-.05,z-.128,z-.015)
        return
    # Sloping apron, timber-lined eaves and an open transom or rafter ends.
    drop=min(.21*d,h*.36)
    yield band('EntryHood','roof',0,d,('v',z-.092,z-drop-.092),('v',z,z-drop))
    yield band('EntrySoffit','wood',0,d-.02,('v',z-.142,z-drop-.142),('v',z-.092,z-drop-.092))
    t=z-drop-.142
    yield band('Drip','frame',d-.042,d,t-.026,t+.148)
    if label=='深框挑檐':
        yield band('LightLine','brass',d-.045,d-.01,t-.046,t-.026,.05)
        yield band('ShadowBox','frame',0,d-.08,t-.095,t,.045)
    elif label=='花格檐廊':
        yield band('GalleryRail','wood',d-.145,d-.075,base,base+.044,.03)
        n=max(2,round(span/.27))
        for j in range(n+1):
            x=a+.058+(span-.116)*j/n
            yield part('GalleryLattice','wood',x-.022,x+.022,d-.147,d-.078,base+.043,t+.01)
        yield band('GalleryRail','wood',d-.14,d-.08,(base+t)/2-.016,(base+t)/2+.016,.056)
    else:
        n=max(2,round(span/(.77 if label=='叠檐挑梁' else .38)))
        for j in range(n+1):
            x=a+.08+(span-.16)*j/n
            yield part('TimberRafter','wood',x-.047,x+.047,0,d-.052,t-.078,t+.02)
            if label=='叠檐挑梁':
                yield part('SteppedArm','trim',x-.068,x+.068,0,d*.64,max(base,t-.17),t-.078)
        if label=='叠檐挑梁':
            yield band('LowerEave','roof',0,d*.5,base,base+.06,.12)


def place_entry(scene,c):
    if not c: return
    from shapely.geometry import box
    scene.level=0
    axis,edge,sign=c['axis'],c['edge'],c['outward']
    for name,mat,l,r,y,v,low,high in canopy_parts(c):
        first,last=edge+sign*y,edge+sign*v
        footprint=box(first,l,last,r) if axis else box(l,first,r,last)
        def z(val):
            if not isinstance(val,tuple): return val
            if val[0]=='v':
                return lambda x0,y0: val[1]+(val[2]-val[1])*(sign*((x0,y0)[1-axis]-edge)-y)/(v-y)
            return lambda x0,y0: val[0]+(val[1]-val[0])*(((x0,y0)[axis]-l)/(r-l))
        scene.prism(name,mat,footprint,z(low),z(high))


def draw_entry(pen,c,face,sign):
    if not c or c['face']!=face: return
    for name,mat,l,r,y,v,low,high in canopy_parts(c):
        def line(pair,top):
            if not isinstance(pair,tuple): return pair,pair
            if pair[0]=='v':
                z=(max if top else min)(pair[1:])
                return z,z
            return pair
        p,q=line(low,False)
        u,w=line(high,True)
        pen.poly([(sign*l,p),(sign*r,q),(sign*r,w),(sign*l,u),(sign*l,p)],'A-ELEV')

def crown_components(faces,cover,eave,ridge,style,allowance):
    """Roof-end elements defined once for PDF/DXF and the actual meshes.
    Both wall caps and ridge tips are inside the roof outline and below the control height.
    """
    from shapely.geometry import LineString
    from shapely.geometry.polygon import orient
    from math import dist
    if not faces or not ridge or style not in ('minnan','huizhou'): return
    rise=ridge-eave
    if style=='minnan':
        if allowance<.105: return
        segments=[(a,b) for f in faces for a,b in zip(f,list(f)[1:]+[f[0]])
                  if min(a[2],b[2])>ridge-.002 and dist(a[:2],b[:2])>.7]
        if not segments: return
        a,b=max(segments,key=lambda p:dist(p[0][:2],p[1][:2]))
        length=dist(a[:2],b[:2])
        for end,other in ((a,b),(b,a)):
            ux,uy=(other[0]-end[0])/length,(other[1]-end[1])/length
            def pt(t):
                return end[0]+ux*t,end[1]+uy*t
            span=min(1.26,length*.46)
            # Curved ridge-end silhouette, with a second, shorter return.
            for depth,scale,mat in ((1,1,'roof'),(.7,.64,'trim')):
                prev=None
                for i in range(9):
                    f=i/8
                    x,y=pt(.025+span*(1-f)*depth)
                    z=ridge+allowance*(.06+.94*f**(4 if depth==1 else 2))*scale
                    if prev:
                        line=LineString([prev[:2],(x,y)])
                        if cover.buffer(.0002).covers(line.buffer(.067,cap_style='flat')):
                            yield ('Swallowtail',mat,prev,(x,y,z),.13,.085)
                    prev=x,y,z
        return
    # Use real end segments. A recessed or L-shaped floor must never receive
    # a fictitious wall spanning the absent part of its bounding rectangle.
    loop=orient(cover).exterior.coords
    segments=[(a,b) for a,b in zip(loop,list(loop)[1:]) if dist(a,b)>1.8]
    if len(faces)==2:
        roof_x=abs(faces[0][1][0]-faces[0][0][0])>.01
        segments=[(a,b) for a,b in segments if (abs(a[0]-b[0])<.001)==roof_x]
    else:
        segments=sorted(segments,key=lambda q:-dist(*q))[:2]
    for a,b in segments:
        length=dist(a,b)
        ux,uy=(b[0]-a[0])/length,(b[1]-a[1])/length
        if len(faces)==2 and allowance<.13: continue
        for l,r,k in ((0,.175,.4),(.175,.35,.74),(.35,.65,1.),(.65,.825,.74),(.825,1.,.4)):
            def pt(f):
                return (a[0]+ux*f*length-uy*.13,a[1]+uy*f*length+ux*.13)
            x,y=pt(l),pt(r)
            cap=eave+(rise+allowance)*k if len(faces)==2 else eave+min(rise,.86)*k
            if cover.buffer(.0002).covers(LineString([x,y]).buffer(.126,cap_style='flat')):
                yield ('Matou','wall',(*x,cap-.075),(*y,cap-.075),.175,cap-eave+.04)
                yield ('MatouCap','trim',(*x,cap),(*y,cap),.25,.078)


def draw_crown(pen,roof,style,axis,sign):
    from shapely import union_all
    from shapely.geometry import LineString
    from site_layout import pieces
    if style not in ('minnan','huizhou'): return
    cover=union_all([Polygon([q[:2] for q in f]) for f in roof['faces']])
    trim=roof.get('policy',{}).get('trim_m',.58)
    walls=[]
    for name,_,a,b,width,depth in crown_components(roof['faces'],cover,roof['eave'],roof['ridge'],style,trim):
        left,right=sign*a[axis],sign*b[axis]
        if abs(left-right)<.001:
            left-=width/2
            right+=width/2
        if name=='Swallowtail':
            pen.line((left,a[2]),(right,b[2]),'A-ROOF')
        else:
            walls.append(Polygon([(left,a[2]),(right,b[2]),(right,b[2]-depth),(left,a[2]-depth)]))
    for p in pieces(union_all(walls),'Polygon'):
        pen.poly(list(p.exterior.coords),'A-ELEV')
