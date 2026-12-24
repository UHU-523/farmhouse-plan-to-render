"""Site-aligned scheme geometry in the imported drawing's metre coordinates."""
from math import cos, radians, sin

from shapely import affinity, maximum_inscribed_circle
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import linemerge, unary_union

from core import fit_preview, fits_house_layout, outline
from itertools import combinations

from scheme_to_design import (CIRCULATION, DOOR_WIDTH, EXTERIOR_WALL, MASTER_MIN_AREA, decompose_L,
                              room_at, room_rect, secondary_room_splits, suite_options)
from scheme_stairs import stair_clearance

SIDE_ANGLES = {'south': 0, 'east': 90, 'north': 180, 'west': 270}


def pieces(geometry, kind):
    if geometry.geom_type == kind and not geometry.is_empty:
        return [geometry]
    return [part for item in getattr(geometry, 'geoms', ()) for part in pieces(item, kind)]


def primary_space(footprint, source_core):
    if footprint.equals(box(*footprint.bounds)):
        return footprint
    if source_core is not None and source_core.equals(box(*source_core.bounds)):
        if footprint.covers(source_core):
            return source_core
        safe = source_core.buffer(-.001, join_style='mitre')
        if footprint.covers(safe) and fits_house_layout(safe.bounds[2] - safe.bounds[0], safe.bounds[3] - safe.bounds[1]):
            return safe
    orthogonal = decompose_L(outline(footprint))
    if orthogonal:
        first, second = map(lambda bounds: box(*bounds), orthogonal)
        if footprint.equals(first.union(second)) and fits_house_layout(first.bounds[2] - first.bounds[0],
                                                                        first.bounds[3] - first.bounds[1]):
            return first
    fit = fit_preview(footprint, None, None, 0, 0, float('inf'))
    if fit is None:
        raise ValueError('体块可用尺寸过小，无法布置完整户型。')
    return fit[0]


def usable_wing(area):
    # Existing layout criterion for assigning an auxiliary room, not a statutory room size.
    return area.area >= 4 and not area.buffer(-.6).is_empty


def unassigned_wings(interior, occupied):
    """Find substantial unprogrammed spaces after deducting rooms and connected annexes."""
    result = []
    for zone in pieces(interior.difference(occupied), 'Polygon'):
        if usable_wing(zone):
            point = zone.buffer(-.45).representative_point()
            result.append(dict(area_m2=round(zone.area, 2), label_at=[point.x, point.y]))
    return result


def auxiliary_spaces(footprint, core, level):
    """Use deep extensions with an opening from circulation or a common room."""
    interior = footprint.buffer(-EXTERIOR_WALL, join_style='mitre')
    if interior.is_empty:
        return []
    zones = []
    for wing in pieces(footprint.difference(core), 'Polygon'):
        net = max(pieces(wing.intersection(interior), 'Polygon'), key=lambda p: p.area, default=None)
        if net is None or not usable_wing(net):
            continue
        spans = []
        for room in level['rooms']:
            if room['name'] not in ('走廊', '过道', '客厅', '餐厨', '家庭厅', '起居餐厨', '门厅', '家政储藏', '储藏', '餐厅', '厨房', '多功能房', '家庭起居室', '书房'):
                continue
            part = box(room['x'], room['y'], room['x'] + room['w'], room['y'] + room['d'])
            spans.extend(pieces(part.boundary.intersection(net.boundary), 'LineString'))
        usable = max(spans, key=lambda line: line.length, default=None)
        if usable is None or usable.length < DOOR_WIDTH + .4:
            continue
        a = usable.interpolate((usable.length - DOOR_WIDTH) / 2)
        b = usable.interpolate((usable.length + DOOR_WIDTH) / 2)
        net_label = net.buffer(-.45).representative_point()
        zones.append({'name': '储藏整理区', 'outline': outline(net), 'area_m2': round(net.area, 2),
                      'label_at': list(net_label.coords[0]), 'opening': [list(a.coords[0]), list(b.coords[0])]})
    return zones


def plan_walls(level, model, footprint, *, height=None):
    inside = footprint.buffer(-EXTERIOR_WALL, join_style='mitre')
    partitions = [box(*room).intersection(inside) for room in model['walls']]
    primary = box(*level['shell'])
    rest = inside.difference(primary)
    if rest.area >= .5:
        partition = primary.boundary.buffer(.05, cap_style='flat', join_style='mitre').intersection(rest.buffer(.06))
        if level.get('room_extension'):
            partition = partition.difference(box(*level['room_extension']['to']).buffer(-.101, join_style='mitre'))
        partitions.append(partition.intersection(inside))
    openings = [op for op in model['openings']
                if height is None or op.get('sill', 0) < height < op.get('head', 2.1)]
    # A passage only cuts partitions. Otherwise an open living/dining link
    # reaching the shell punches a full-height slit through the facade.
    exterior = [box(*op['at']).buffer(.008, join_style='mitre') for op in openings
                if op.get('facade') or op.get('type') == 'window']
    interior = [box(*op['at']).buffer(.008, join_style='mitre')
                for op in [*openings, *model.get('passages', ())]
                if not op.get('facade') and op.get('type') != 'window']
    interior += [LineString(zone['opening']).buffer(.12, cap_style='flat') for zone in level['auxiliary']]
    skin = footprint.difference(inside).difference(unary_union(exterior))
    return skin.union(unary_union(partitions).difference(unary_union(interior)))


def _swing(opening):
    from conceptdesign.model import Opening
    from conceptdesign.rules import swing_discs
    item = Opening('door', opening['at'], opening['hinge'] in ('E', 'N'),
                   1 if opening['opens'] in ('N', 'E') else -1)
    (x, y), radius, a, b = swing_discs(item)[0]
    if (b - a) % 360 != 90:
        a = b
    return Polygon([(x, y), *((x + radius * cos(radians(a + i)), y + radius * sin(radians(a + i)))
                              for i in range(0, 91, 5))])


def resolve_door_swings(level, model, footprint):
    walls = plan_walls(level, model, footprint)
    obstacle = walls.union(unary_union(stair_clearance(model)))
    opposite = dict(N='S', E='W', S='N', W='E')
    boundary = footprint.buffer(.005)
    doors = [op for op in model['openings'] if op['type'] == 'door' and op.get('operation') != 'sliding']

    def choices(op):
        hinge, into = op['hinge'], op['opens']
        directions = (into,) if op.get('facade') else (into, opposite[into])
        for direction in directions:
            for pivot in (hinge, opposite[hinge]):
                arc = _swing({**op, 'hinge': pivot, 'opens': direction})
                if boundary.covers(arc) and obstacle.intersection(arc).area <= .001:
                    yield pivot, direction, arc

    # Try the original handing first. If another door becomes blocked, revisit
    # earlier pivots before rejecting the floor. Never move the door aperture.
    def attempt(i, selected, budget):
        if i == len(doors):
            return selected
        for choice in choices(doors[i]):
            if budget[0] <= 0:
                return None
            budget[0] -= 1
            if all(choice[2].intersection(item[2]).area <= .001 for item in selected):
                found = attempt(i+1, selected+[choice], budget)
                if found is not None:
                    return found
        return None

    resolved = attempt(0, [], [96]) if len(doors) <= 32 else None
    used, conflicts = [], 0
    for i, opening in enumerate(doors):
        choice = resolved[i] if resolved else next((c for c in choices(opening)
                  if all(c[2].intersection(arc).area <= .001 for arc in used)), None)
        if choice:
            opening.update(hinge=choice[0], opens=choice[1])
            used.append(choice[2])
        else:
            conflicts += 1
    return conflicts


def room_size(room):
    a, b, c, d = room['rect']
    return sorted((c-a, d-b))


def independent_room(floor, index):
    rooms = floor['rooms']
    return any(op['type'] == 'door' and len(op['rooms']) == 2 and op['rooms'][1] == index
               and rooms[op['rooms'][0]]['use'] in CIRCULATION and rooms[op['rooms'][0]]['name'] != '楼梯间'
               for op in floor['openings'])


def access_links(floor):
    """Direct links to public circulation and private suites checked separately."""
    from scheme_to_design import _use
    rooms = floor['rooms']
    uses = [r.get('use') or _use(r.get('name','')) for r in rooms]
    public = {i for i,u in enumerate(uses) if u in CIRCULATION and rooms[i].get('name')!='楼梯间'}
    neighbours = [set() for _ in rooms]
    for op in [*(o for o in floor.get('openings',()) if o.get('type')=='door'), *floor.get('passages',())]:
        pair=op.get('rooms') or ()
        if len(pair)==2 and all(type(i) is int and 0<=i<len(rooms) for i in pair):
            a,b=pair
            neighbours[a].add(b)
            neighbours[b].add(a)
    direct = {i for i,ids in enumerate(neighbours) if ids & public}
    wet = {i for i,u in enumerate(uses) if u in ('bath','wc')}
    shared = any(i in direct and rooms[i]['name']!='主卫' and
                 all(uses[j]!='bedroom' for j in neighbours[i]) for i in wet)
    private = {i for i in wet if shared and rooms[i]['name']=='主卫' and len(neighbours[i])==1
               and all(j in direct and rooms[j]['name']=='主卧' for j in neighbours[i])}
    private.update(i for i, room in enumerate(rooms) if room['name']=='套内衣帽间'
                   and len(neighbours[i])==1 and all(j in direct and rooms[j]['name']=='主卧' for j in neighbours[i]))
    private.update(i for i, room in enumerate(rooms) if room['name']=='卧内衣帽间'
                   and len(neighbours[i])==1 and all(j in direct and uses[j]=='bedroom' for j in neighbours[i]))
    return direct, private, neighbours


def bathroom_access(floor):
    rooms = floor['rooms']
    baths = {i for i, room in enumerate(rooms) if room['use'] in ('bath', 'wc')}
    suites = {i for i in baths if rooms[i]['name'] == '主卫'}
    for opening in floor['openings']:
        if opening['type'] != 'door' or len(opening['rooms']) != 2:
            continue
        first, second = opening['rooms']
        if rooms[first]['use'] == 'bedroom' and second in baths:
            suites.add(second)
    shared = {i for i in baths - suites if independent_room(floor, i)}
    return suites, shared


def master_merge_options(level, index, reserved=()):
    """小进深地块兜底：把候选卧室与相邻的书房/储藏/多功能房等并成矩形主卧。

    依次尝试并入 1~3 间相邻“可合并”房间，只有并集仍是矩形（无凹口）且面积达到
    MASTER_MIN_AREA 时才给出方案。yield (proposal, merged_index)。
    reserved：本轮明确要求保留的房间类型（如“增加书房”时的书房），不参与合并，
    避免主卧合并把用户点名的房间吃掉（此时会改从其它楼层的可合并房间兜底）。
    """
    rooms = level['rooms']
    base_room = rooms[index]
    base = box(*room_rect(base_room))
    merge_names = ('书房', '储藏', '家政储藏', '农具储藏', '衣帽间', '茶室', '多功能房',
                   '影音室', '棋牌室', '健身房')
    mergeable = []
    for k, room in enumerate(rooms):
        if k == index:
            continue
        name = room['name']
        if name in reserved:
            continue
        if name not in merge_names and not ('储藏' in name and name not in ('露台预留区', '储藏整理区')):
            continue
        shape = box(*room_rect(room))
        if shape.area > .2:
            mergeable.append((k, shape))
    if not mergeable:
        return
    seen = set()
    for count in range(1, min(3, len(mergeable)) + 1):
        for combo in combinations(range(len(mergeable)), count):
            chosen = [mergeable[i] for i in combo]
            removed = {k for k, _ in chosen}
            union = unary_union([base, *[shape for _, shape in chosen]])
            rect = box(*union.bounds)
            if abs(union.area - rect.area) > .01 or rect.area < MASTER_MIN_AREA - 1e-8:
                continue
            key = tuple(round(value, 3) for value in rect.bounds)
            if key in seen:
                continue
            seen.add(key)
            new_rooms, merged_index = [], None
            for idx, room in enumerate(rooms):
                if idx == index:
                    merged_index = len(new_rooms)
                    new_rooms.append(room_at(base_room, '主卧', rect.bounds))
                elif idx in removed:
                    continue
                else:
                    new_rooms.append(room)
            proposal = {**level, 'rooms': new_rooms}
            extension = proposal.get('room_extension')
            if extension and (extension.get('name') in [rooms[k]['name'] for k in removed]
                              or extension.get('name') == base_room['name']):
                proposal.pop('room_extension', None)
            yield proposal, merged_index


def _suite_dressing_options(proposal):
    """Shorten the long strip with storage, keeping the wet end near the common bath."""
    wet = proposal['rooms'][-1]
    rect = room_rect(wet)
    axis = int(wet['d'] > wet['w'])
    common = [box(*room_rect(r)) for r in proposal['rooms'] if r['name'] in ('卫生间','公卫')]
    ends = []
    for side in (axis, axis+2):
        bath, closet = list(rect), list(rect)
        span=max(1.85,min(3.5,(rect[axis+2]-rect[axis])*.46))
        bath[side] = closet[(side+2)%4] = rect[side] + (span if side < 2 else -span)
        if min(bath[2]-bath[0],bath[3]-bath[1]) < 1.45:
            continue
        gap = min((box(*bath).distance(r) for r in common), default=0)
        rooms = proposal['rooms'][:-1] + [room_at(wet, '套内衣帽间', closet), room_at(wet, '主卫', bath)]
        ends.append((gap, {**proposal,'rooms':rooms}))
    return [pair[1] for pair in sorted(ends, key=lambda p:p[0])]


def refine_sleeping_rooms(levels, floors, footprint, core, required, extra_rooms, draw_floor, clearance=.6):
    """Accept a re-partition only after checking the actual rooms, openings and stair access."""
    def windowed(floor, index):
        return any(op['type'] == 'window' and op['room'] == index for op in floor['openings'])

    def habitable(floor, index, minimum):
        short, long = room_size(floor['rooms'][index])
        return (short >= 2.7 - 1e-6 and short * long >= minimum - 1e-8 and long <= 2.5*short
                and windowed(floor, index) and independent_room(floor, index))

    def compatible(proposal, trial, current, conflicts):
        return (not set(trial['unconnected_rooms']).difference(current['unconnected_rooms'])
                and (not current.get('stair_connected') or trial.get('stair_connected'))
                and resolve_door_swings(proposal, trial, footprint) <= conflicts)

    def bedroom_count():
        return sum(habitable(floor, index, 8) for floor in floors for index, room in enumerate(floor['rooms'])
                   if room['use'] == 'bedroom')

    master_locations = [(i, j) for i, floor in enumerate(floors) for j, room in enumerate(floor['rooms'])
                        if (room['use'] == 'bedroom' and room['name'] != '老人房'
                            or i > 0 and room['name'] in ('书房', '多功能房', '家庭起居室'))
                        and habitable(floor, j, MASTER_MIN_AREA)]
    master_locations.sort(key=lambda ij: (floors[ij[0]]['rooms'][ij[1]]['name'] in extra_rooms,
                                           ij[0] != 1, floors[ij[0]]['rooms'][ij[1]]['use'] != 'bedroom', ij[0]))
    fallback = None
    master_done = False
    for i, j in master_locations:
        level, floor = levels[i], floors[i]
        conflicts = resolve_door_swings(level, floor, footprint)
        # Cuts arrive nearest to the shared bath first. Keep the first workable
        # oversized cut only as a fallback while looking for a shorter wet room.
        suite = None
        proposals = list(suite_options(level, j))
        while proposals:
            proposal = proposals.pop(0)
            trial = draw_floor(i, proposal)
            bath = len(trial['rooms']) - 1
            short, long = room_size(trial['rooms'][bath])
            split = trial['rooms'][bath-1]['name'] == '套内衣帽间'
            if not split and short*long > 8 + 1e-8 and short >= 1.45 - 1e-6:
                proposals[:0] = _suite_dressing_options(proposal)
            if split and (not windowed(trial,bath) or min(room_size(trial['rooms'][bath-1])) < 1.45 - 1e-6
                          or bath-1 not in access_links(trial)[1] or not 5 <= short*long <= 8):
                continue
            if (short >= 1.45 - 1e-6 and 3 <= short*long <= 9
                    and habitable(trial, j, MASTER_MIN_AREA)
                    and any(op['type'] == 'door' and op['rooms'] == [j, bath] for op in trial['openings'])
                    and bathroom_access(trial)[1]
                    and compatible(proposal, trial, floor, conflicts)):
                if split:
                    from scheme_program import bedroom_program, small_room_program
                    beds, _ = bedroom_program(trial, clearance)
                    fixtures, _ = small_room_program(trial, clearance)
                    fitted = {row['room_index'] for row in beds + fixtures if row['fits']}
                    if not {j, bath-1, bath}.issubset(fitted):
                        continue
                if suite and windowed(suite[1], len(suite[1]['rooms'])-1) and not windowed(trial, bath):
                    continue
                if short*long <= 8 + 1e-8:
                    suite = proposal, trial
                    break
                if suite is None:
                    suite = proposal, trial
        if suite:
            levels[i], floors[i] = suite
            master_done = True
            break
        else:
            if fallback is None:
                proposal = {**level, 'rooms': level['rooms'][:]}
                proposal['rooms'][j] = {**level['rooms'][j], 'name': '主卧', 'func': '卧室'}
                trial = draw_floor(i, proposal)
                if habitable(trial, j, MASTER_MIN_AREA) and compatible(proposal, trial, floor, conflicts):
                    fallback = i, proposal, trial
    else:
        if fallback is not None:
            i, proposal, trial = fallback
            levels[i], floors[i] = proposal, trial
            master_done = True

    if not master_done:
        # 兜底：浅进深放不下 16㎡ 主卧时，把相邻书房/储藏并入卧室合成矩形主卧
        candidates = []
        for i, floor in enumerate(floors):
            for j, room in enumerate(floor['rooms']):
                # 允许“卧室”或上层的书房/多功能房作基底；窗与独立入口等合并后再整体校验
                if room['use'] != 'bedroom' and not (i > 0 and room['name'] in ('书房', '多功能房', '家庭起居室', '茶室')):
                    continue
                candidates.append((i, j))
        candidates.sort(key=lambda ij: (floors[ij[0]]['rooms'][ij[1]]['name'] == '老人房', ij[0], ij[1]))
        for i, j in candidates:
            level, floor = levels[i], floors[i]
            conflicts = resolve_door_swings(level, floor, footprint)
            for proposal, merged in master_merge_options(level, j, reserved=set(extra_rooms or ())):
                trial = draw_floor(i, proposal)
                if (habitable(trial, merged, MASTER_MIN_AREA)
                        and compatible(proposal, trial, floor, conflicts)):
                    levels[i], floors[i] = proposal, trial
                    master_done = True
                    break
            if master_done:
                break

    count = bedroom_count()
    for i in reversed(range(len(levels))):
        for j, room in enumerate(levels[i]['rooms']):
            short, long = room_size(floors[i]['rooms'][j])
            if room['name'] not in ('次卧', '卧室', '客房', '儿童房', '书房', '多功能房') or short*long < 23:
                continue
            # Prefer a spare bedroom when occupancy calls for it, otherwise use the original brief.
            if count < required or room['name'] == '多功能房':
                extra = '客房'
            elif '书房' in extra_rooms and not any(r['name'] == '书房' for l in levels for r in l['rooms']):
                extra = '书房'
            else:
                extra = '多功能房'
            level, floor = levels[i], floors[i]
            conflicts = resolve_door_swings(level, floor, footprint)
            for proposal, children in secondary_room_splits(level, footprint, j, extra):
                occupied = core
                if proposal.get('room_extension'):
                    occupied = core.union(box(*proposal['room_extension']['to']))
                proposal['auxiliary'] = auxiliary_spaces(footprint, occupied, proposal)
                trial = draw_floor(i, proposal)
                suites, shared = bathroom_access(trial)
                if (all(habitable(trial, child, 8) for child in children)
                        and (not suites or shared)
                        and compatible(proposal, trial, floor, conflicts)):
                    levels[i], floors[i] = proposal, trial
                    count = bedroom_count()
                    break


def turning_route(land, building, door, turn_direction):
    x, y = door.coords[0]
    south = land.bounds[1] - 1
    free = land.difference(building)
    for offset in (.65, 1, 1.5, 2, 3):
        turn_x = x + turn_direction * offset
        ray = LineString([(turn_x, south), (turn_x, y)])
        hits = pieces(land.boundary.intersection(ray), 'Point')
        edge = max((hit.y for hit in hits if hit.y < y - .75), default=None)
        if edge is None:
            continue
        # An inner notch is not a street approach if the ray re-enters the site.
        if land.intersection(LineString([(turn_x, south), (turn_x, edge - .001)])).length > .001:
            continue
        approach = [(x, y), (turn_x, y)]
        core = LineString([*approach, (turn_x, edge + .55)]).buffer(.5, cap_style='flat', join_style='mitre')
        paving = LineString([*approach, (turn_x, edge - 1)]).buffer(.6, cap_style='flat', join_style='mitre')
        for path in pieces(free.intersection(paving), 'Polygon'):
            if (path.is_valid and path.buffer(.001).covers(core)
                    and path.boundary.intersection(land.boundary.buffer(.0001)).length >= 1):
                return path
    return None


def pedestrian_route(land, footprint, side, door, *, door_side=None):
    if side not in SIDE_ANGLES or door is None:
        return None
    angle = SIDE_ANGLES[side]
    rotate = lambda shape, degrees: affinity.rotate(shape, degrees, origin=(0, 0))
    local_land, local_building = (rotate(shape, -angle) for shape in (land, footprint))
    local_door = rotate(Point(door), -angle)
    if door_side is not None and door_side != side:
        relative = (SIDE_ANGLES[door_side] - angle) % 360
        if relative not in (90, 270):
            return None
        path = turning_route(local_land, local_building, local_door, 1 if relative == 90 else -1)
        return rotate(path, angle) if path is not None else None
    x, y = local_door.coords[0]
    line = LineString([(x, local_land.bounds[1] - 1), (x, y)])
    roadside = max((hit.y for hit in pieces(local_land.boundary.intersection(line), 'Point')
                    if hit.y < y - .5), default=None)
    if roadside is None or y - roadside <= .75:
        return None
    trial = local_land.difference(local_building).intersection(box(x - .6, roadside - 1, x + .6, y))
    for path in pieces(trial, 'Polygon'):
        if (path.distance(local_door) < .002 and path.boundary.intersection(local_land.boundary.buffer(.0001)).length >= 1
                and path.buffer(.001).covers(LineString([(x, roadside+.55), (x, y)]).buffer(.5, cap_style='flat'))):
            return rotate(path, angle)
    return None


def parking_approach(land, building, pedestrian, unused):
    x0, _, x1, _ = land.bounds
    left, _, right, _ = building.bounds
    centres = (right + 1.6, left - 1.6, (x0 + x1) / 2, x0 + 1.5, x1 - 1.5)
    return parking_at_centres(land, building, pedestrian, unused, centres)


def parking_at_centres(land, building, pedestrian, unused, centres, *, front_line=None):
    _, y0, _, y1 = land.bounds
    front = building.bounds[1]
    # Projected metre geometry is rounded to four decimals at the API boundary.
    tolerance = .0002
    edge_band = land.boundary.buffer(tolerance)
    for x in centres:
        for y in (front_line,) if front_line is not None else (y0 + .5, y0 + 1.5, y0 + 3, min(front - 5.2, y1 - 5.2)):
            trial = box(x - 1.25, y, x + 1.25, y + 5)
            if not unused.covers(trial):
                continue
            lane = box(x - 1.25, y0 - .1, x + 1.25, y + .1).intersection(land)
            if (lane.geom_type != 'Polygon' or lane.area <= .1 or lane.intersection(building).area > .000001
                    or pedestrian.intersection(trial.union(lane)).area >= .01):
                continue
            # Derive one continuous street-contact span from the clipped approach.
            contacts = pieces(lane.boundary.intersection(edge_band), 'LineString')
            if not contacts:
                continue
            mouth = max(pieces(linemerge(contacts), 'LineString'),
                        key=lambda line: line.bounds[2] - line.bounds[0], default=None)
            if mouth is None or mouth.bounds[2] - mouth.bounds[0] < 2.4:
                continue
            mouth_top = mouth.bounds[3]
            if mouth_top >= y - tolerance:
                continue
            core = box(x - 1.2, mouth_top, x + 1.2, y)
            if lane.buffer(tolerance).covers(core):
                return trial, lane.difference(trial)
    return None, None


def opening_aprons(openings):
    """Concept design keep-clear areas for low-level doors and windows, in plan metres."""
    aprons = []
    for op in openings:
        side = op.get('facade')
        if not side:
            continue
        x, y, u, v = op['at']
        reach = 1.8 if op['type'] == 'window' else 1.25
        dx, dy = (.20, reach) if side in ('n', 's') else (reach, .20)
        aprons.append(box(x-dx, y-dy, u+dx, v+dy))
    return unary_union(aprons)


def garden_walk(patio, paths, clear):
    """Find a metre-wide straight or dogleg link. Both ends must meet a route, not a point."""
    if paths.is_empty:
        return None
    from shapely.ops import nearest_points
    c = patio.centroid
    targets = []
    for p in pieces(paths, 'Polygon'):
        core = p.intersection(clear).buffer(-.48)
        if not core.is_empty:
            targets.extend((nearest_points(c, core)[1], core.representative_point()))
    for target in sorted(targets, key=c.distance):
        for pivot in [(c.x,target.y),(target.x,c.y),None]:
            pts = [c, pivot, target] if pivot else [c, target]
            strip = LineString(pts).buffer(.5, cap_style='flat', join_style='mitre')
            if not clear.covers(strip):
                continue
            for link in pieces(strip.difference(paths).difference(patio),'Polygon'):
                if (link.area > .02 and not link.interiors
                        and link.boundary.intersection(paths.buffer(.0002)).length >= .99
                        and link.boundary.intersection(patio.buffer(.0002)).length >= .99):
                    return link
    return None


def audit_garden(emb):
    """Recheck the actual embedded site, not the generator's status flag."""
    garden = emb.get('garden')
    if not garden:
        return []
    site = emb.get('site_plan') or {}
    ground = emb['levels'][0]
    land = Polygon(emb['land_outline'])
    building = Polygon(ground['outline'])
    approaches = {k: Polygon(site[k]) for k in ('paving_outline','secondary_path') if site.get(k)}
    paths = unary_union(list(approaches.values()))
    cars = unary_union([Polygon(r) for r in site.get('driveway') or []] +
                       [box(*s['rect']) for s in site.get('parking') or []])
    results = []
    if paths.intersection(cars).area > .001:
        results.append('车位或车道占用行人通道')
    if 'paving_outline' not in approaches:
        results.append('缺少人行入户通路，院落与出入口连通性待核')
    elif ground.get('entrance') and approaches['paving_outline'].distance(Point(ground['entrance'])) > .002:
        results.append('人行主通路未衔接首层入户门，请核对门洞位置')
    if any(p.distance(land.boundary) > .002 or p.distance(building) > .002 for p in approaches.values()):
        results.append('人行通路与地界或建筑之间存在断点')
    if paths.union(cars).difference(land.difference(building)).area > .002:
        results.append('人车通道越出地界或穿入建筑')
    clear = land.buffer(-.22,join_style='mitre').difference(building.union(cars))
    def zones(name):
        return unary_union([Polygon(z['outline'], z.get('holes',[])) for z in garden.get('zones', [])
                            if z['name']==name])
    patio, walk = zones('活动晾晒'), zones('庭院步道')
    if patio.union(walk).difference(clear).area > .002:
        results.append('活动区或园路与围墙、建筑、停车区域冲突')
    if not patio.is_empty:
        route = paths.union(walk).union(patio).buffer(.001).buffer(-.46)
        if not any(p.intersects(paths) and p.intersects(patio) for p in pieces(route,'Polygon')):
            results.append('晾晒区缺少连续步道，检查转角、路宽与停车冲突')
    elif garden.get('access_note'):
        results.append(garden['access_note'])
    apron = opening_aprons(ground.get('openings',[]))
    reserve = clear.difference(paths.union(walk).union(patio))
    for i,tree in enumerate(garden.get('trees',[]),1):
        if not .1 < tree['radius_m'] <= 10:
            results.append(f'院树 {i} 树冠半径异常')
            continue
        crown = Point(tree['at']).buffer(tree['radius_m'])
        if not reserve.buffer(.002).covers(crown):
            results.append(f'院树 {i} 树冠越界或占用建筑、通道、车位及其他冠幅')
        if crown.intersection(apron).area > .001:
            results.append(f'院树 {i} 侵入首层门窗前预留带')
        reserve = reserve.difference(crown)
    return results


def courtyard_layout(land, footprint, entrance, parking, courtyard, door=None, secondary=None, *,
                     door_side=None, parking_count=1, openings=()):
    """Fit pedestrian approaches and parking inside the surveyed parcel."""
    # If no street was specified, try the actual exterior door, never overwrite a chosen side.
    inferred = entrance not in SIDE_ANGLES and door_side in SIDE_ANGLES
    if inferred:
        entrance = door_side
    angle = SIDE_ANGLES.get(entrance, 0)
    rotate = lambda shape, degrees: affinity.rotate(shape, degrees, origin=(0, 0))
    local_land, local_building = (rotate(shape, -angle) for shape in (land, footprint))
    unused = local_land.difference(local_building)
    stalls, drives = [], []
    main_path = pedestrian_route(land, footprint, entrance, door, door_side=door_side)
    if inferred and main_path is None:
        for side in SIDE_ANGLES:
            if side == door_side:
                continue
            main_path = pedestrian_route(land, footprint, side, door, door_side=door_side)
            if main_path is not None:
                entrance = side
                angle = SIDE_ANGLES[side]
                local_land, local_building = (rotate(shape, -angle) for shape in (land, footprint))
                unused = local_land.difference(local_building)
                break
    secondary_path = pedestrian_route(land, footprint, *secondary) if secondary else None
    if main_path is not None and secondary_path is not None and main_path.intersection(secondary_path).area > .02:
        secondary_path = None
    pedestrian = unary_union([path for path in (main_path, secondary_path) if path is not None])
    local_pedestrian = rotate(pedestrian, -angle)
    if entrance in SIDE_ANGLES and parking:
        first, drive = parking_approach(local_land, local_building, local_pedestrian, unused)
        if first is not None:
            stalls, drives = [first], [drive]
        if parking_count > 1 and first is not None:
            x0, y0, x1, y1 = local_land.bounds
            for frontage in dict.fromkeys((first.bounds[1], y0+.5, y0+1.5, y0+3, min(local_building.bounds[1]-5.2, y1-5.2))):
                row, approaches = [], []
                centres = [x0 + 1.25 + i*.25 for i in range(max(0, int((x1-x0-2.5)/.25)+1))]
                while centres and len(row) < parking_count:
                    stall, drive = parking_at_centres(local_land, local_building, local_pedestrian, unused,
                                                       centres, front_line=frontage)
                    if stall is None:
                        break
                    row.append(stall)
                    approaches.append(drive)
                    centres = [x for x in centres if x >= stall.bounds[2] + 1.4]
                if len(row) > len(stalls):
                    stalls, drives = row, approaches
                if len(stalls) == parking_count:
                    break
    stalls = [rotate(stall, angle) for stall in stalls]
    drives = [rotate(drive, angle) for drive in drives]
    remainder = land.difference(footprint.union(pedestrian).union(unary_union(stalls + drives)))
    candidates = [p for p in pieces(remainder, 'Polygon') if p.area >= 1 and not p.buffer(-.55).is_empty]
    yard = max(candidates, key=lambda p: p.area, default=None) if courtyard else None
    candidate = None
    if yard is not None:
        def zone(name, area):
            label = area.representative_point()
            shell = outline(area)
            holes = [[list(point) for point in ring.coords[:-1]] for ring in area.interiors]
            if not Polygon(shell, holes).is_valid:
                # Rounding can collapse a narrow connection or move the shell into a hole.
                shell = [list(point) for point in area.exterior.coords[:-1]]
            return {'name': name, 'area_m2': round(area.area, 2), 'outline': shell,
                    'holes': holes, 'label_at': list(label.coords[0])}
        candidate = zone('连续院落', yard)
        clear = land.buffer(-.27,join_style='mitre').difference(
            footprint.union(unary_union(stalls+drives)).buffer(.08,join_style='mitre'))
        sheltered = yard.buffer(-.15).intersection(clear)
        use = []
        candidate.update(trees=[], access_status='pending', access_note='未找到可衔接入户路的晾晒区，活动及通行空间待核')
        if not sheltered.is_empty:
            # Try the open centre and then a closer pocket before sacrificing access.
            pockets = [sheltered, sheltered.intersection(pedestrian.buffer(3.8,quad_segs=3))]
            for pocket in pockets:
                if pedestrian.is_empty or pocket.area < 2.1:
                    continue
                circle = maximum_inscribed_circle(pocket, tolerance=.10)
                x, y = circle.coords[0]
                size = min(2.4, circle.length * 1.3)
                # A rectangular forecourt can fit even when the circle's inscribed square cannot.
                sizes = [(size,size)] if size >= 1.45 else [
                    (2.4,1.5),(1.5,2.4),(1.8,1.45),(1.45,1.8),(1.45,1.45)]
                for w,h in sizes:
                    patio = box(x-w/2, y-h/2, x+w/2, y+h/2)
                    if not sheltered.covers(patio):
                        continue
                    link = garden_walk(patio, pedestrian, clear)
                    if link is not None and yard.buffer(.0001).covers(link):
                        use.extend([zone('活动晾晒', patio), zone('庭院步道', link)])
                        candidate.update(access_status='linked', access_note='活动区接入人行通路，园路试排宽 1.00 m，晾晒日照、坡度和高差待核')
                        sheltered = sheltered.difference(patio.union(link))
                        break
                if use:
                    break
            landscape = max(pieces(sheltered, 'Polygon'), key=lambda p: p.area, default=None)
            if landscape is not None and landscape.area >= 2:
                use.append(zone('绿化留地', landscape))
            reserve = sheltered.buffer(-.18,quad_segs=3).difference(
                footprint.buffer(.96,quad_segs=4).union(opening_aprons(openings)))
            for i in range(min(3, 1+int(reserve.area/42))):
                if reserve.area < 1.4:
                    break
                circle = maximum_inscribed_circle(reserve,tolerance=.055)
                x, y = circle.coords[0]
                radius = min(circle.length*.91, 1.52 if i==0 else 1.13)
                if radius < .68:
                    break
                candidate['trees'].append(dict(at=[round(x,4),round(y,4)],radius_m=round(radius,4)))
                disk = Point(x,y).buffer(radius+.26,quad_segs=6)
                reserve = reserve.difference(disk)
                sheltered = sheltered.difference(disk)
        candidate['zones'] = use
        label_room = sheltered.buffer(-.32)
        if not label_room.is_empty:
            candidate['label_at'] = list(label_room.representative_point().coords[0])
    site = {'boundary': outline(land), 'street_side': {'south': 'S', 'east': 'E', 'north': 'N', 'west': 'W'}.get(entrance, 'S'),
            'paving': [], 'paving_outline': outline(main_path), 'secondary_path': outline(secondary_path),
            'driveway': [outline(p) for drive in drives for p in pieces(drive, 'Polygon')],
            'parking': [{'rect': list(stall.bounds), 'facing': {0: 'N', 90: 'W', 180: 'S', 270: 'E'}[angle]} for stall in stalls],
            'parking_requested': parking_count if parking else 0, 'approach_inferred': inferred,
            'trees': 'none', 'labels': [] if yard is None or label_room.is_empty else [
                {'name': '院落候选', 'at': candidate['label_at']}]}
    return site, candidate


def buildability(north, site):
    return [
        {'label': '测绘红线与批准条件', 'status': 'needs_review', 'note': '核对权属、逐边退线、限高和审批图。'},
        {'label': '场地出入口、停车与排水', 'status': 'needs_review',
         'note': ('入户路径已试放，' if site['paving_outline'] else '入户路径待确认，') + '核对道路开口、转弯、高差及雨水出口。'},
        {'label': '日照、采光及通风', 'status': 'needs_review',
         'note': ('已记录图面方向，' if north is not None else '真北待确认，') + '补充邻房高度、遮挡与季节风资料。'},
        {'label': '地基、结构、抗震和防火', 'status': 'needs_review', 'note': '结合勘察、邻房和当地规则由专业人员校核。'},
        {'label': '给排水和无障碍', 'status': 'needs_review', 'note': '复核管井、洁具、净宽、坡度、门槛及设备条件。'},
    ]
