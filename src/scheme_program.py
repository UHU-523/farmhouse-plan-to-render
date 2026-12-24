"""Check furniture layouts and clear space at concept scale."""
from shapely.geometry import LineString, box
from shapely.ops import unary_union

from site_layout import _swing, pieces
from bedroom_quality import RATIO_TARGET, band as bedroom_band


FURNITURE = {
    '客厅': ([('沙发', (0, 0, 2, .85)), ('茶几', (.5, 1.23, 1.45, 1.71))], (0, .85, 2, 1.23)),
    '餐厅': ([('餐桌', (.25, .55, 1.45, 1.30)), ('椅', (.37, .12, .79, .55)),
            ('椅', (.91, .12, 1.33, .55)), ('椅', (.37, 1.30, .79, 1.73)),
            ('椅', (.91, 1.30, 1.33, 1.73))], (.12, 0, 1.59, 1.85)),
    '厨房': ([('冰箱', (0, 0, .63, .62)), ('洗涤', (.63, 0, 1.43, .62)),
            ('备餐', (1.43, 0, 2.03, .62)), ('灶台', (2.03, 0, 2.64, .62))], (0, .62, 2.64, 1.52)),
}
PLACEMENT_OFFSETS = ((0, 0), (1, 0), (0, 1), (1, 1), (.5, .5), (.5, 0), (.5, 1), (0, .5), (1, .5))

# Comfort bands are fitting preferences. Shape, access and equipment determine acceptance.
RATIO_TARGETS = {'bedroom': RATIO_TARGET, 'living': 1.65, 'dining': 1.65, 'kitchen': 2.35,
                 'bath': 1.9, 'storage': 2.4}


def room_targets(name, width, depth):
    """User preferences in net metres, shared by search and drawing review."""
    area = width * depth
    band = bedroom_band(name)
    if any(label in name for label in ('客卫', '厕所')):
        band = (2, 6)
    elif any(label in name for label in ('主卫', '公卫', '次卫', '卫生间', '卫浴')):
        band = (3, 8)

    deviation = max(band[0]-area, area-band[1], 0) if band else 0
    grid = [min(abs(span-round(span/step)*step) for step in (.3, 1.)) for span in (width, depth)]
    return {'band': band, 'area_deviation_m2': deviation, 'grid_deviation_m': grid}


def room_proportions(floor):
    result = []
    for room in floor['rooms']:
        target = RATIO_TARGETS.get(room['use'])
        if target is None:
            continue
        x, y, a, b = room['rect']
        width, depth = a-x, b-y
        if min(width, depth) <= 0:
            continue
        ratio = max(width, depth) / min(width, depth)
        result.append({'room': room['name'], 'net_width_m': round(width, 3), 'net_depth_m': round(depth, 3),
                       'ratio': round(ratio, 3), 'score': round(min(1, target / ratio), 3)})
    return result


def _placement(zone, fixtures, aprons, swings, needs_clearance, *, offsets=PLACEMENT_OFFSETS, mirror=False):
    outlines = [r for _, r in fixtures] + list(aprons)
    total_w = max(r[2] for r in outlines)
    total_d = max(r[3] for r in outlines)
    x0, y0, x1, y1 = zone
    transforms = ((False, False), (False, True), (True, False), (True, True)) if mirror else (
        (False, False), (False, True))
    bounds=[(s,s.bounds) for s in swings if not s.is_empty]
    for transpose in (False, True):
        w, d = (total_d, total_w) if transpose else (total_w, total_d)
        if w > x1-x0+1e-6 or d > y1-y0+1e-6:
            continue
        for fx, fy in offsets:
            x = x0 + fx * (x1-x0-w)
            y = y0 + fy * (y1-y0-d)
            for reflect, rotate in transforms:
                mapped = []
                for a, b, c, e in outlines:
                    if transpose:
                        a, b, c, e = b, a, e, c
                    if reflect:
                        a, c = w-c, w-a
                    if rotate:
                        a, b, c, e = w-c, d-e, w-a, d-b
                    mapped.append((x+a, y+b, x+c, y+e))
                placed = mapped[:len(fixtures)]
                collision = mapped if needs_clearance else placed
                if any(r[2]>a and r[0]<c and r[3]>b and r[1]<e and
                       swing.intersection(box(*r)).area > .001 for r in collision for swing,(a,b,c,e) in bounds):
                    continue
                yield ([{'name': label, 'rect': list(rect)} for (label, _), rect in zip(fixtures, placed)],
                       [box(*rect) for rect in mapped[len(fixtures):]])


def _attached(room, fixtures, portals, aprons, route_width):
    if not portals:
        return False
    clear = box(*room).difference(unary_union([box(*f['rect']) for f in fixtures]))
    for route in pieces(clear.buffer(-route_width/2, join_style='mitre'), 'Polygon'):
        reach = route.buffer(route_width/2 + .19)
        if all(reach.intersects(portal) for portal in portals) and all(reach.intersects(apron) for apron in aprons):
            return True
    return False


def _portal(opening, route_width):
    x0, y0, x1, y1 = opening['at']
    center = box(x0, y0, x1, y1).centroid
    if not opening.get('open_plan'):
        return center
    # A shared opening can be crossed away from its midpoint. Exclude the
    # ends where the required clear route would overlap the wall returns.
    width, depth = x1-x0, y1-y0
    span = max(width, depth)
    if span < route_width - 1e-6:
        return LineString()
    if span <= route_width + 1e-6:
        return center
    half = route_width / 2
    if width >= depth:
        return LineString([(x0+half, center.y), (x1-half, center.y)])
    return LineString([(center.x, y0+half), (center.x, y1-half)])


def fit_public_doors(ground,route_width=.6):
    """Try a pocket slider only with an uninterrupted shared wall beside the opening."""
    result=public_program(ground,route_width)
    if '厨房' not in result['missing']: return result
    for op in ground['openings']:
        ids=op.get('rooms',())
        if (op.get('type')!='door' or op.get('facade') or len(ids)!=2 or op.get('operation')=='sliding'
                or not any(ground['rooms'][j]['name']=='厨房' for j in ids)):
            continue
        a,b=op['at'][:2]
        axis=int(op['at'][2]-a < op['at'][3]-b)
        start,end=op['at'][axis],op['at'][axis+2]
        lo=max(ground['rooms'][j]['rect'][axis] for j in ids)
        hi=min(ground['rooms'][j]['rect'][axis+2] for j in ids)
        if max(start-lo,hi-end)<end-start+.04: continue
        old=op.copy()
        op.update(operation='sliding',slide_direction='low' if start-lo>=hi-end else 'high')
        trial=public_program(ground,route_width)
        if set(trial['missing'])<set(result['missing']): return trial
        op.clear()
        op.update(old)
    return result


def public_program(ground, route_width=.6):
    resolved, furniture, failures = {}, [], []
    for i, room in enumerate(ground['rooms']):
        name, rect = room['name'], room['rect']
        if name not in (*FURNITURE, '客餐厅'):
            continue
        opening = [op for op in ground['openings'] if i in op.get('rooms', [])]
        passages = [op for op in ground['passages'] if i in op['rooms']]
        portals = [_portal(op, route_width) for op in [*opening, *passages]]
        swings = [_swing(op) for op in opening if op.get('operation')!='sliding']
        has_window = any(op['type'] == 'window' and op['room'] == i for op in ground['openings'])
        if name == '厨房' and not has_window:
            failures.append('厨房缺少可核对的外窗及排烟面')
            continue
        x, y, a, b = rect
        layouts = []
        if name == '客餐厅':
            for fraction in (.50, .58, .42):
                if b-y >= a-x:
                    v = y + (b-y)*fraction
                    areas = ([x,y,a,v], [x,v,a,b])
                else:
                    u = x + (a-x)*fraction
                    areas = ([x,y,u,b], [u,y,a,b])
                layouts.extend((areas, areas[::-1]))
            names = ('客厅', '餐厅')
        else:
            layouts, names = [(rect,)], (name,)

        def fit(index, current, aprons):
            if index == len(names):
                return current if _attached(rect, current, portals, aprons, route_width) else None
            name = names[index]
            fixtures, apron = FURNITURE[name]
            for items, clearances in _placement(zones[index], fixtures, [apron], swings, name == '厨房'):
                selected = fit(index+1, current + items, aprons + clearances)
                if selected is not None:
                    return selected
            return None

        for zones in layouts:
            selected = fit(0, [], [])
            if selected is not None:
                for role, zone in zip(names, zones):
                    resolved[role] = {'room': name, 'zone': zone, 'window': has_window}
                furniture.extend(selected)
                break
        else:
            failures.append(f'{name}的家具、设备或通行净空无法同时布置')
    missing = [name for name in FURNITURE if name not in resolved]
    return {'rooms': resolved, 'required': list(FURNITURE), 'missing': missing, 'issues': failures,
            'furniture': furniture}


def bedroom_program(floor, clearance):
    checks, placed = [], []
    # Allow millimetre rounding while keeping the advertised clear width.
    route_width = clearance - .001
    for index, room in enumerate(floor['rooms']):
        if room['use'] != 'bedroom':
            continue
        doors = [op for op in floor['openings'] if op['type'] == 'door' and index in op.get('rooms', ())]
        portals = [_portal(op, clearance) for op in doors]
        swings = [_swing(op) for op in doors]
        width = 1.5 if '主卧' in room['name'] else 1.0
        bed = ('床', (0, 0, width, 2.0))
        side = width+clearance
        foot = 2.0+clearance
        clearances = [(width, 0, side, 2.0), (0, 2.0, side, foot)]
        # The wardrobe can face the access strip beside the bed or its foot.
        wardrobes = [(side, 0, side+.6, 1.2), (0, foot, 1.2, foot+.6)]
        match = None
        if portals:
            for wardrobe in wardrobes:
                pattern = [bed, ('衣柜', wardrobe)]
                placements = _placement(room['rect'], pattern, clearances, swings, True, mirror=True)
                match = next((items for items, aprons in placements
                              if _attached(room['rect'], items, portals, aprons, route_width)), None)
                if match:
                    break
        checks.append({'room_index': index, 'name': room['name'], 'fits': match is not None,
                       'bed_width_m': width, 'target_clearance_m': clearance})
        if match:
            placed.extend(match)
    return checks, placed


# ---------------------------------------------------------------- 小房间（卫生间/储藏等）
SMALL_ROOM_USES = ('bath', 'wc', 'storage', 'laundry')


def _small_patterns(use, name):
    """洁具/储物摆法（m）：(名称, (x0,y0,x1,y1))；同一个房间从前到后给几种方案。"""
    if '衣帽' in name:
        return (
            ([('衣柜', (0, 0, .6, 1.2)), ('衣柜', (1.1, 0, 1.7, 1.2))],
             [(.6, 0, 1.1, 1.2), (1.7, 0, 2.2, 1.2)]),
            ([('衣柜', (0, 0, .6, 1.2))], [(.6, 0, 1.1, 1.2)]),
        )
    if use in ('bath', 'wc'):
        return (
            ([('马桶', (0, 0, .4, .7)), ('洗手盆', (.55, 0, 1.05, .45)), ('淋浴', (1.2, 0, 2.1, .9))],
             [(0, .7, .4, 1.2), (.55, .45, 1.05, .85)]),
            ([('马桶', (0, 0, .4, .7)), ('洗手盆', (.55, 0, 1.05, .45))],
             [(0, .7, .4, 1.2), (.55, .45, 1.05, .85)]),
            ([('马桶', (0, 0, .4, .7))], [(0, .7, .4, 1.2)]),
        )
    if use in ('storage', 'laundry'):
        return (
            ([('储物架', (0, 0, .45, 1.1)), ('储物架', (1.0, 0, 1.45, 1.1))],
             [(.45, 0, .95, 1.1), (1.45, 0, 1.95, 1.1)]),
            ([('储物架', (0, 0, .45, 1.1))], [(.45, 0, .95, 1.1)]),
        )
    return ()


def _small_fit(room, patterns, swings, portals, route):
    """在「净矩形 − 门扇扇形」内找摆法：先要求一条不窄于 route 的通行带，放不下再放宽。"""
    fallback=None
    for fixtures, aprons in patterns:
        for items, clearances in _placement(room['rect'], fixtures, aprons, swings, True, mirror=True):
            if any(portal.intersects(box(*item['rect']).buffer(.02)) for portal in portals for item in items):
                continue
            if portals and _attached(room['rect'], items, portals, clearances, route):
                return items,True
            if fallback is None:
                fallback=items
    return fallback,False


def small_room_program(floor, clearance=.6):
    """卫生间/储藏/衣帽间：放洁具/储物；门扇扫掠扇形不算有效空间，实在放不下就把该房间的门改平移门。"""
    checks, placed = [], []
    route = min(max(.45, clearance * .75), .6)
    for index, room in enumerate(floor['rooms']):
        use, name = room.get('use'), room.get('name', '')
        if use not in SMALL_ROOM_USES and '衣帽' not in name:
            continue
        patterns = _small_patterns(use, name)
        if not patterns:
            continue
        doors = [op for op in floor['openings'] if op['type'] == 'door' and index in op.get('rooms', ())]
        portals = [_portal(op, route) for op in doors]
        swings = [_swing(op) for op in doors if op.get('operation') != 'sliding']
        found,route_ok = _small_fit(room, patterns, swings, portals, route)
        already_sliding = bool(doors) and all(op.get('operation') == 'sliding' for op in doors)
        operation = ('sliding' if already_sliding else 'swing') if found is not None else None
        if found is None and any(op.get('operation') != 'sliding' for op in doors):
            # 平开门占掉扇形后放不下：改平移门（不扫掠室内），再放一次
            found,route_ok = _small_fit(room, patterns, [], portals, route)
            if found is not None:
                for op in doors:
                    op['operation'] = 'sliding'
                operation = 'sliding'
        checks.append({'room_index': index, 'name': name, 'use': use, 'fits': found is not None, 'route_verified':route_ok,
                       'door_operation': operation or 'swing',
                       'fixtures': [item['name'] for item in found] if found else []})
        if found:
            placed.extend(found)
    return checks, placed
