"""Net sleeping-area checks and bounded local repair. These are household preferences."""
from math import isfinite

from scheme_to_design import BEDROOM_MIN_PREFERENCE_M2, MASTER_MIN_AREA, room_at, room_rect

RATIO_TARGET = 1.55
MAX_RATIO = 2.0
EPS = 1e-8


def band(name):
    if '主卧' in name:
        return (20, 30)
    if any(label in name for label in ('小卧', '儿童房', '客房')):
        return (8, 12)
    if any(label in name for label in ('卧室', '次卧', '老人房', '长辈房', '父母房')):
        return (15, 20)


def assess(room):
    """Use clear dimensions only. A missing or inverted rectangle is not a pass."""
    name = room.get('name') or ''
    preferred = band(name)
    if preferred is None and room.get('use') != 'bedroom':
        return None
    preferred = preferred or (15, 20)
    master = '主卧' in name
    minimum = MASTER_MIN_AREA if master else BEDROOM_MIN_PREFERENCE_M2
    min_side = 2.7 if master else 2.4
    maximum = preferred[1]
    result = dict(band_m2=preferred, min_area_m2=minimum, min_side_m=min_side,
                  max_ratio=MAX_RATIO, measured=False, passes=False, area_m2=None,
                  short_m=None, long_m=None, ratio=None, notes=[], issues=['缺少有效净尺寸，请核实墙内净边界'])
    rect = room.get('net_rect')
    if (not isinstance(rect, (list, tuple)) or len(rect) != 4 or
            any(type(v) not in (float, int) or not isfinite(v) for v in rect)):
        return result
    x,y,u,v = rect
    short, long = sorted((u-x,v-y))
    if short <= 0 or not isfinite(short*long) or not isfinite(long/short):
        return result
    area, ratio = short*long, long/short
    issues, notes = [], []
    if area < minimum-EPS:
        issues.append(f'净面积 {area:.2f} ㎡ 低于项目下限 {minimum:g} ㎡')
    elif area > maximum+EPS:
        issues.append(f'净面积 {area:.2f} ㎡ 超出项目上限 {maximum:g} ㎡，宜分隔或让给相邻房间')
    elif area < preferred[0]-EPS:
        notes.append(f'净面积 {area:.2f} ㎡，项目优选 {preferred[0]}–{maximum} ㎡')
    if short < min_side-EPS:
        issues.append(f'净短边 {short:.3f} m 低于项目目标 {min_side:g} m')
    if ratio > MAX_RATIO+EPS:
        issues.append(f'长宽比 {ratio:.3f} 超过项目上限 {MAX_RATIO:g}，宜缩短长边或增加面宽')
    elif ratio > RATIO_TARGET+EPS:
        notes.append(f'长宽比 {ratio:.2f}，宜接近或低于 {RATIO_TARGET:g}')
    result.update(measured=True, passes=not issues, area_m2=round(area, 3),
                  short_m=round(short, 3), long_m=round(long, 3), ratio=round(ratio, 4),
                  issues=issues, notes=notes)
    return result


def _cost(check):
    if not check or not check['measured']:
        return 0
    low, high = check['band_m2']
    area = check['area_m2']
    return (100*len(check['issues']) + max(0, low-area, area-high)
            + 10*max(0, check['ratio']-RATIO_TARGET))


def _moves(level, floor):
    """Slide only a shared, full-length partition. Do not move the service core."""
    raw = level['rooms']
    net = floor['rooms']
    checks = [assess(dict(room, net_rect=room['rect'])) for room in net]
    for i, check in enumerate(checks):
        if not check or not check['measured'] or raw[i].get('extended'):
            continue
        if check['passes'] and check['ratio'] <= 1.8:
            continue
        for j, other in enumerate(net):
            if i == j or raw[j].get('extended'):
                continue
            if not checks[j] and other['name'] not in ('衣帽间', '储藏', '家政储藏', '多功能房', '书房'):
                continue
            a,b = room_rect(raw[i]), room_rect(raw[j])
            for side in range(4):
                perp = (side+1)%2
                opposite = (side+2)%4
                if abs(a[side]-b[opposite]) > EPS or any(abs(a[k]-b[k]) > EPS for k in (perp,perp+2)):
                    continue
                for step in (-.3,.3,-.6,.6,-.9,.9,-1.2,1.2,-1.5,1.5):
                    r,s = list(net[i]['rect']),list(other['rect'])
                    r[side] += step
                    s[opposite] += step
                    w,d = s[2]-s[0],s[3]-s[1]
                    if min(w,d) < 1.2 or max(w,d) > 4*min(w,d):
                        continue
                    if not checks[j] and other['name'] in ('书房','多功能房') and (min(w,d)<2.4 or w*d<8):
                        continue
                    first = assess(dict(net[i],net_rect=r))
                    second = assess(dict(other,net_rect=s))
                    if not first['passes'] or (second and not second['passes']):
                        continue
                    gain = _cost(check)+_cost(checks[j])-_cost(first)-_cost(second)
                    if gain < .25:
                        continue
                    x,y = list(a),list(b)
                    x[side] += step
                    y[opposite] += step
                    rooms = raw[:]
                    rooms[i] = room_at(raw[i], raw[i]['name'], x)
                    rooms[j] = room_at(raw[j], raw[j]['name'], y)
                    yield gain, abs(step), i,j,rooms


def _closets(level, floor):
    # A narrow hall may have room for just one bedroom door. Keep that door
    # and turn a strip at the opposite end into a private walk-in wardrobe.
    from scheme_to_design import PARTITION
    for i, (raw, room) in enumerate(zip(level['rooms'],floor['rooms'])):
        check = assess(dict(room, net_rect=room['rect']))
        if not check or not check['measured'] or check['passes'] or raw.get('extended'):
            continue
        if room['name']=='主卧' and any(r['name']=='套内衣帽间' for r in floor['rooms']):
            continue
        if check['area_m2'] < check['min_area_m2'] + 4:
            continue
        a = room_rect(raw)
        r = room['rect']
        # Cut at 300 mm intervals from the longer side first. A storage strip
        # cannot absorb arbitrarily large surplus just to make a room pass.
        for axis in sorted((0,1),key=lambda ax:r[ax]-r[ax+2]):
            for span in (1.8,2.1,2.4,2.7,3.0,3.15,3.3):
                for side in (axis,axis+2):
                    other=(side+2)%4
                    sleep=list(a)
                    storage=list(a)
                    net=list(r)
                    sign=1 if side<2 else -1
                    sleep[side]=storage[other]=a[side]+sign*span
                    net[side]=sleep[side]+sign*PARTITION/2
                    after = assess(dict(room,net_rect=net))
                    side_length = abs(r[1-axis]-r[3-axis])
                    closet_width = span-abs(r[side]-a[side])-PARTITION/2
                    if (not after['passes'] or closet_width*side_length>11 or side_length>4*closet_width):
                        continue
                    rooms = level['rooms'][:]
                    rooms[i] = room_at(raw,raw['name'],sleep)
                    rooms.append(room_at({},'卧内衣帽间',storage))
                    yield _cost(check)-_cost(after),span,i,len(rooms)-1,rooms
                if r[axis+2]-r[axis]-span < check['min_side_m']-.3:
                    break


def _candidates(level, floor):
    """Try a closet only after every shortlisted partition move fails re-drawing."""
    for generate, limit in ((_moves, 3), (_closets, 4)):
        yield from sorted(generate(level, floor), key=lambda m: (-m[0], m[1]))[:limit]


def improve(levels, floors, footprint, draw_floor, clearance):
    """Re-draw before accepting a change. Preserve room functions and outside edges."""
    from shapely.geometry import box
    from site_layout import auxiliary_spaces, independent_room, resolve_door_swings
    from scheme_program import bedroom_program
    for k, (level, floor) in enumerate(zip(levels, floors)):
        if level.get('room_extension'):
            continue
        for _,distance,i,j,rooms in _candidates(level, floor):
            candidate = dict(level, rooms=rooms)
            # Keep every existing wing and its access opening unchanged.
            if level.get('auxiliary') and auxiliary_spaces(footprint, box(*level['shell']), candidate) != level['auxiliary']:
                continue
            trial = draw_floor(k,candidate)
            if trial['unconnected_rooms'] or trial.get('stair_connected') is False:
                continue
            if resolve_door_swings(candidate, trial, footprint):
                continue
            changed = [idx for idx in (i,j) if trial['rooms'][idx]['use']=='bedroom']
            windows = {op['room'] for op in trial['openings'] if op['type']=='window'}
            if any(index not in windows or not independent_room(trial,index) or
                   not assess(dict(trial['rooms'][index],net_rect=trial['rooms'][index]['rect']))['passes']
                   for index in changed):
                continue
            if j == len(level['rooms']):
                from scheme_program import small_room_program
                if not any(op.get('rooms') == [i,j] for op in trial['openings']):
                    continue
                fixtures,_ = small_room_program(trial,clearance)
                if not any(s['room_index']==j and s['fits'] for s in fixtures):
                    continue
            beds, _ = bedroom_program(trial,clearance)
            if not all(b['fits'] for b in beds):
                continue
            candidate['bedroom_adjustment'] = dict(rooms=[rooms[i]['name'],rooms[j]['name']],shift_m=distance,
                                                    action='增设卧内衣帽间' if j==len(level['rooms']) else '平移隔墙')
            levels[k], floors[k] = candidate, trial
            break
