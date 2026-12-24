"""Measured dimensions and exact paper-space annotation checks for scheme drawings."""
from math import dist

from conceptdesign.cad import text_width


PLAN_WIDTH_MM = 252
PLAN_HEIGHT_MM = 142
MIN_SEGMENT_M = .01
# Calibrated with train_sheet_quality.py; no training library is required at runtime.
CHAIN_CLEARANCE_MM = .55
CHAIN_NUDGE_MM = .80
CHAIN_LANE_STEP_MM = 3.6


def present_points(points):
    ordered=sorted(set(round(p,4) for p in points))
    marks=[]
    for point in ordered:
        if not marks or point-marks[-1]>=MIN_SEGMENT_M:
            marks.append(point)
    if len(marks)>1:
        marks[-1]=ordered[-1]
    return marks


def adjacent(marks):
    return list(zip(marks,marks[1:]))


def dimension_chains(shape, openings):
    """Return measured endpoints in plan coordinates and their outside paper rows."""
    x0,y0,x1,y1=shape.bounds
    vertices=list(shape.exterior.coords)[:-1]
    raw_x=[x for x,_ in vertices]
    raw_y=[y for _,y in vertices]
    definition = {
        's': (0,y0,-1,(x0,x1)),
        'n': (0,y1,1,(x0,x1)),
        'w': (1,x0,1,(y0,y1)),
        'e': (1,x1,-1,(y0,y1)),
    }
    chains=[]
    for side,(axis,edge,sign,endpoints) in definition.items():
        def segments(values):
            if axis == 0:
                return [((a,edge),(b,edge)) for a,b in adjacent(values)]
            return [((edge,a),(edge,b)) for a,b in adjacent(values)]

        openings_on_face=[op['at'] for op in openings if op.get('facade')==side]
        if openings_on_face:
            marks=[p for opening in openings_on_face for p in (opening[axis],opening[axis+2])
                   if endpoints[0] <= p <= endpoints[1]]
            if marks:
                # Side elevations of the plan have horizontal window IDs alongside vertical dimensions.
                gap = 10.5 if axis == 1 else 7.5
                chains.append(('openings',side,sign*gap,segments(present_points([*endpoints,*marks]))))
        if side in ('s','e'):
            chains.append(('overall',side,sign*26.,segments(endpoints)))
            shell_edges=present_points(raw_x if axis==0 else raw_y)
            if len(shell_edges)>2:
                chains.append(('outline',side,sign*17.,segments(shell_edges)))
    return chains


def text_lanes(lengths, centers, clearance=CHAIN_CLEARANCE_MM, nudge=CHAIN_NUDGE_MM):
    """Place native dimension text in short rows, with most numbers on the first row."""
    lanes=[]
    placement=[]
    for length, position in zip(lengths,centers):
        label=str(round(length*1000))
        half=text_width(label,2.5)*.5+clearance
        for index, used in enumerate([*lanes, []]):
            match=None
            for shift in (0.,nudge,-nudge):
                point=position+shift
                interval=(point-half,point+half)
                if all(interval[1]<=a or interval[0]>=b for a,b in used):
                    match=shift,interval
                    break
            if match is not None:
                if index==len(lanes):
                    lanes.append(used)
                shift,interval=match
                used.append(interval)
                placement.append((index,shift))
                break
    return placement


def staged_dimension_rows(shape, openings, scale):
    """Provide a stable audit ledger in model metres and paper millimetres."""
    for kind,side,offset,pairs in dimension_chains(shape,openings):
        axis=0 if side in ('s','n') else 1
        factor=1000/scale
        sizes=[dist(a,b) for a,b in pairs]
        centers=[(a[axis]+b[axis])*.5*factor for a,b in pairs]
        yield kind,side,offset,pairs,text_lanes(sizes,centers)


def boundary_rows(source_site):
    vertices=list(source_site.exterior.coords)[:-1]
    return [(f'J{i+1}',f'J{((i+1)%len(vertices))+1}',
             f'{a[0]:.3f}',f'{a[1]:.3f}',f'{b[0]:.3f}',f'{b[1]:.3f}',f'{dist(a,b):.3f}')
            for i,(a,b) in enumerate(zip(vertices,vertices[1:]+vertices[:1]))]


ROOMS_PER_SHEET = 14


def room_values(width, depth):
    """Quantize only at presentation, using the original drawing coordinates."""
    return round(width*1000), round(depth*1000), f'{width*depth:.2f}'


def room_rows(model):
    rows=[]
    for i,level in enumerate(model['levels'],1):
        for k,room in enumerate(level['rooms'],1):
            x,y,a,b=room['rect']
            rows.append((f'{i}-{k:02d}',room['name'],*map(str,room_values(a-x,b-y))))
    return rows
