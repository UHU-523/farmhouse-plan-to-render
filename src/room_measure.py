"""Room annotations in the local XY basis of the plan, before 3-D rotation."""
from math import isfinite

from shapely import maximum_inscribed_circle
from shapely.errors import GEOSException
from shapely.geometry import box, LineString, Polygon, Point

from sheet_dimensions import room_values, ROOMS_PER_SHEET
from site_layout import pieces


def partial_axes(region):
    """Two chords through one clear point. A chord never jumps across a recess."""
    point = maximum_inscribed_circle(region, tolerance=.01).coords[0]
    x,y = point
    x0,y0,x1,y1 = region.bounds
    axes = []
    for line in ([(x0-1,y),(x1+1,y)], [(x,y0-1),(x,y1+1)]):
        spans = pieces(region.intersection(LineString(line)), 'LineString')
        segment = next(seg for seg in spans if seg.distance(Point(point))<1e-7)
        axes.append([segment.coords[0], segment.coords[-1]])
    return point, axes


def measurements(embedded):
    """Call only after verifying page binding. A missing record gets no guessed dimensions."""
    result=[]
    sheets=embedded['evidence']['sheets']
    ordinal=0
    for floor,level in enumerate(embedded['levels'],1):
        hull=Polygon(level['outline']).buffer(.002)
        records=[]
        rooms=level.get('rooms') or []
        annexes=level.get('auxiliary') or []
        if len(rooms)+len(annexes)>200:
            raise ValueError('单层房间数量超限')
        for aux,group in ((False,rooms),(True,annexes)):
            for index,r in enumerate(group,1):
                sheet=f'A-{501+ordinal//ROOMS_PER_SHEET}' if not aux else ''
                ordinal+=int(not aux)
                tag=f"{floor}-{'F' if aux else ''}{index:02d}"
                record=dict(id=tag, name=str(r.get('name') or ('附属区域' if aux else '房间'))[:40],
                            floor=floor-1, plan=f'A-{101+floor}', sheet=sheet if sheet in sheets else '',
                            auxiliary=aux, kind='pending')
                records.append(record)
                try:
                    if aux:
                        points=r.get('outline')
                        if not points or len(points)>512:
                            continue
                        if not all(len(p)==2 and all(isfinite(z) for z in p) for p in points):
                            continue
                        region=Polygon(points)
                        x,y,u,v=region.bounds
                        w,d=u-x,v-y
                    else:
                        x,y,w,d=(float(r[k]) for k in ('x','y','w','d'))
                        if not all(isfinite(z) for z in (x,y,w,d)): continue
                        region=box(x,y,x+w,y+d)
                    if not (.001<w<=500 and .001<d<=500 and region.is_valid
                            and region.area>.0001 and hull.covers(region)):
                        continue
                    if aux and not region.equals(region.envelope):
                        anchor,axes=partial_axes(region)
                        width,depth=[round(LineString(segment).length*1000) for segment in axes]
                        area=f'{region.area:.2f}'
                        kind='chord'
                    else:
                        width,depth,area=room_values(w,d)
                        anchor=(x+w/2,y+d/2)
                        axes=[[(x,y),(x+w,y)],[(x,y),(x,y+d)]]
                        kind='rect'
                    record.update(kind=kind,area_m2=area,width_mm=width,depth_mm=depth,
                                  anchor=anchor,ring=list(region.exterior.coords)[:-1],axes=axes)
                except (ValueError, TypeError, KeyError, OverflowError, StopIteration, GEOSException):
                    continue
        result.append(records)
    return result
