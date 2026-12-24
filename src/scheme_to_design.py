"""把方案页的矩形房间布局转成 architectural-concept-design 引擎的 design.json。

坐标约定与引擎一致：x 向东、y 向北，平面北为 +y；单位米。
房间矩形用 [x0, y0, x1, y1]（外墙到外墙），引擎按 building.exterior_wall 自动生成外墙。
"""
from __future__ import annotations
from collections import deque
from math import ceil

from shapely.geometry import LineString, box

from scheme_stairs import landing_span, stair_geometry

USE_MAP = {
    "老人房": "bedroom", "主卧": "bedroom", "次卧": "bedroom", "客房": "bedroom", "儿童房": "bedroom", "卧室": "bedroom", "小卧": "bedroom",
    "书房": "study",
    "客厅": "living", "客餐厅": "living", "起居": "living", "家庭厅": "living", "多功能房": "other", "餐厅": "dining",
    "餐厨": "kitchen", "厨房": "kitchen",
    "卫生间": "bath", "主卫": "bath", "公卫": "bath", "次卫": "bath", "客卫": "wc", "卫浴": "bath", "厕所": "wc",
    "门厅": "hall", "入户": "hall", "楼梯间": "hall", "走廊": "corridor", "过道": "corridor",
    "卧内衣帽间": "storage", "套内衣帽间": "storage", "储藏": "storage", "储物": "storage", "农具储藏": "storage", "杂物": "storage",
    "阳光房": "sunroom", "阳台": "terrace", "露台": "terrace", "晒台": "terrace", "廊": "terrace",
    "车库": "garage", "设备": "plant", "洗衣": "laundry",
}
EXTERIOR_WALL = 0.3
PARTITION = 0.1
DOOR_WIDTH = 0.9
# 住宅设计规范 GB 50096-2011 5.8.7 表 5.8.7：起居室（厅）/卧室门洞 ≥0.90m，厨房 ≥0.80m，卫生间 ≥0.70m。
# 卫生间、储藏等小房间用 0.8m 门（门扇扇形更小），并允许在 ≥0.7m 的共享墙上开门。
DOOR_MIN_WIDTH = 0.7
DOOR_WIDTH_BY_USE = {'bath': 0.8, 'wc': 0.8, 'storage': 0.8, 'laundry': 0.8, 'kitchen': 0.8}
EPS = 1e-6
SUN_WINDOW_WEIGHT = .6  # Selected on the 400-case fitting split.
MASTER_MIN_AREA = 16.0
# User-facing room-size preferences. These are soft targets: they drive layout
# choice, scoring and visible notes, but are not substituted for statutory limits.
BEDROOM_MIN_PREFERENCE_M2 = 8.0
BATHROOM_MIN_PREFERENCE_M2 = 5.0
SHARED_BATH_PREFERRED_WIDTH_M = 3.0
SHARED_BATH_PREFERRED_DEPTH_M = 2.0
SINGLE_STOREY_BATH_PREFERRED_WIDTH_M = 3.3
SINGLE_STOREY_BATH_PREFERRED_DEPTH_M = 1.85
GLASS_SLIDING_ROOM_TERMS = ('阳台', '露台', '阳光房')
CIRCULATION = {'hall', 'corridor', 'living', 'dining'}
OPEN_PLAN = {'corridor', 'living', 'dining'}
WINDOW_POLICIES = ('standard', 'south_tall', 'graded')
WINDOW_POLICY_LABELS = {
    'standard': '标准窗（窗台0.90m／高窗1.45m，窗顶2.10m）',
    'south_tall': '南向落地大窗（南向客厅/卧室落地，其余标准窗／高窗）',
    'graded': '分级窗型（南向落地 · 东西大窗 · 北向标准 · 卫浴高窗）',
}
WINDOW_DAYLIGHT_RATIO = 1 / 6  # GB 50033-2013：住宅卧室、起居室（厅）、厨房窗地面积比约 1/6
WINDOW_GUARD_HEIGHT = 1.10


def _use(name):
    for key, value in USE_MAP.items():
        if key in name:
            return value
    return "other"


def _window_tier(name, side, north, policy, storey):
    """Window sill/head/width rules by room use, true orientation and policy.

    卫浴/储藏等高窗沿用现状；非隐私房间按“南向落地/大窗、东西大窗、北向标准窗”
    分级。落地窗与低窗台窗另设防护栏杆并采用安全玻璃（GB 50096-2011 5.8.1、
    《建筑安全玻璃管理规定》第六条）。
    """
    use = _use(name)
    if use=='sunroom':
        return dict(tier='阳光房大窗',sill=.32,head=min(2.5,storey-.5),cap=3.6,share=.87)
    if use in ('bath', 'wc', 'storage', 'hall', 'corridor', 'laundry'):
        return {'tier': '高窗', 'sill': 1.45, 'head': 2.1, 'cap': 1.1, 'share': .72}
    if north is None:
        sector = 'south' if side == 's' else ('eastwest' if side in ('e', 'w') else 'north')
    else:
        bearing = (north + dict(n=0, e=90, s=180, w=270)[side]) % 360
        sector = ('south' if 135 <= bearing <= 225 else
                  'eastwest' if 45 <= bearing < 135 or 225 < bearing <= 315 else 'north')
    if policy not in ('south_tall', 'graded'):
        return {'tier': '标准窗', 'sill': .9, 'head': 2.1, 'cap': 2.8, 'share': .72}
    tall_head = max(2.1, min(2.5, storey - .55))
    east_head = max(2.1, min(2.3, storey - .55))
    if sector == 'south':
        if use in ('living', 'bedroom', 'dining'):
            return {'tier': '落地窗', 'sill': .30 if use == 'living' else .45,
                    'head': tall_head, 'cap': 3.3 if use in ('living','dining') else 3., 'share': .82}
        return {'tier': '大窗', 'sill': .9, 'head': tall_head, 'cap': 2.8, 'share': .76}
    if policy == 'graded' and sector == 'eastwest':
        return {'tier': '大窗', 'sill': .9, 'head': east_head, 'cap': 2.8, 'share': .76}
    return {'tier': '标准窗', 'sill': .9, 'head': 2.1, 'cap': 2.8, 'share': .72}


def _label(rect):
    return [round((rect[0] + rect[2]) / 2, 3), round((rect[1] + rect[3]) / 2, 3)]


def _shell(rects):
    x0 = min(r[0] for r in rects)
    y0 = min(r[1] for r in rects)
    x1 = max(r[2] for r in rects)
    y1 = max(r[3] for r in rects)
    return [x0, y0, x1, y1]


def _on_shell(rect, shell, side):
    """判断房间的某条边是否贴 shell（外墙边）。"""
    sx0, sy0, sx1, sy1 = shell
    x0, y0, x1, y1 = rect
    if side == "s":
        return abs(y0 - sy0) < EPS
    if side == "n":
        return abs(y1 - sy1) < EPS
    if side == "w":
        return abs(x0 - sx0) < EPS
    if side == "e":
        return abs(x1 - sx1) < EPS
    return False


def _shared_edges(rects):
    """所有房间之间的共享边：yield (i, j, orientation, a, b, pos)（a..b 为重叠段）。"""
    for i, ra in enumerate(rects):
        ax0, ay0, ax1, ay1 = ra
        for j in range(i + 1, len(rects)):
            bx0, by0, bx1, by1 = rects[j]
            if abs(ay1 - by0) < EPS or abs(ay0 - by1) < EPS:
                y = ay1 if abs(ay1 - by0) < EPS else ay0
                a, b = max(ax0, bx0), min(ax1, bx1)
                if b - a > EPS:
                    yield i, j, "h", a, b, y
            elif abs(ax1 - bx0) < EPS or abs(ax0 - bx1) < EPS:
                x = ax1 if abs(ax1 - bx0) < EPS else ax0
                a, b = max(ay0, by0), min(ay1, by1)
                if b - a > EPS:
                    yield i, j, "v", a, b, x


def _walls(rects, shell, uses=None):
    """房间之间的共享边 → 隔墙矩形（去重，0.1 m 厚）。

    客餐厅与公共交通空间可敞开。楼梯间只在到达平台开通口，保留梯段旁的分隔。
    """
    stairs = {i for i, name in enumerate(uses or ()) if name == '楼梯间'}
    uses = [(_use(name) if isinstance(name, str) else name) for name in (uses or [])]
    if len(uses) != len(rects):
        uses = [None] * len(rects)
    seen = set()
    walls = []
    for i, j, orientation, a, b, pos in _shared_edges(rects):
        if i not in stairs and j not in stairs and uses[i] in CIRCULATION and uses[j] in CIRCULATION:
            continue
        key = (orientation, round(a, 3), round(b, 3), round(pos, 3))
        if key in seen:
            continue
        seen.add(key)
        if orientation == "h":
            walls.append([a, pos - PARTITION / 2, b, pos + PARTITION / 2])
        else:
            walls.append([pos - PARTITION / 2, a, pos + PARTITION / 2, b])
    return walls


def _adjacency(rects, shell):
    """房间之间的共享边：{(i, j): (orientation, overlap_a, overlap_b, pos)}"""
    graph = {}
    for i, ra in enumerate(rects):
        ax0, ay0, ax1, ay1 = ra
        for j in range(i + 1, len(rects)):
            bx0, by0, bx1, by1 = rects[j]
            # 水平共享：A 北边 = B 南边 或 A 南边 = B 北边
            if abs(ay1 - by0) < EPS or abs(ay0 - by1) < EPS:
                y = ay1 if abs(ay1 - by0) < EPS else ay0
                overlap_a, overlap_b = max(ax0, bx0), min(ax1, bx1)
                if overlap_b - overlap_a >= DOOR_MIN_WIDTH - EPS:
                    graph[(i, j)] = ("h", overlap_a, overlap_b, y)
            # 垂直共享：A 东边 = B 西边 或 A 西边 = B 东边
            elif abs(ax1 - bx0) < EPS or abs(ax0 - bx1) < EPS:
                x = ax1 if abs(ax1 - bx0) < EPS else ax0
                overlap_a, overlap_b = max(ay0, by0), min(ay1, by1)
                if overlap_b - overlap_a >= DOOR_MIN_WIDTH - EPS:
                    graph[(i, j)] = ("v", overlap_a, overlap_b, x)
    return graph


def _door(orientation, a, b, pos, parent_dir, bias=None, width=DOOR_WIDTH):
    """Center a door on its shared span to preserve clearance at wall returns."""
    c = (a + b) / 2
    half = width / 2
    if b - a >= width + .2 and bias is not None:
        c = b - half - .10 if bias == 'end' else a + half + .10
    if orientation == "h":
        # 水平墙，门跨 y，沿 x 宽
        at = [c - half, pos - PARTITION / 2, c + half, pos + PARTITION / 2]
        hinge = "W"
        opens = "N" if parent_dir == "n" else "S"
    else:
        # 垂直墙，门跨 x，沿 y 宽
        at = [pos - PARTITION / 2, c - half, pos + PARTITION / 2, c + half]
        hinge = "S"
        opens = "E" if parent_dir == "e" else "W"
    return [round(v, 3) for v in at], hinge, opens


def _parent_dir(orientation, rect_child, rect_parent, pos):
    """门扇向子节点（被进入的房间）内开，避免多扇门扇挤在走廊里。"""
    if orientation == "h":
        return "n" if rect_child[1] >= pos - EPS else "s"
    return "e" if rect_child[0] >= pos - EPS else "w"


def _entrance_door(rect, shell, side, net_rect=None):
    x0, y0, x1, y1 = rect
    if not _on_shell(rect, shell, side):
        return None
    half = DOOR_WIDTH / 2
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    if net_rect is not None:
        axis = 0 if side in ('s', 'n') else 1
        low = net_rect[axis] + half + .01
        high = net_rect[axis + 2] - half - .01
        if high < low - EPS:
            return None
        if axis == 0:
            cx = min(high, max(cx, low))
        else:
            cy = min(high, max(cy, low))
    if side in ('s', 'n') and x1 - x0 >= DOOR_WIDTH + .4:
        return ([cx - half, y0, cx + half, y0 + EXTERIOR_WALL], "W", "N") if side == 's' else (
            [cx - half, y1 - EXTERIOR_WALL, cx + half, y1], "E", "S")
    if side in ('w', 'e') and y1 - y0 >= DOOR_WIDTH + .4:
        return ([x0, cy - half, x0 + EXTERIOR_WALL, cy + half], "N", "E") if side == 'w' else (
            [x1 - EXTERIOR_WALL, cy - half, x1, cy + half], "S", "W")
    return None


def exterior_openings(rect, name, facade, doors, policy='standard', north=None, storey=3.2,
                      style_key='xinzhongshi', *, net_rect=None):
    """Use only true exposed wall spans, reserving returns and clearance at door jambs.

    policy: standard / south_tall / graded；north 为图面 +Y 的真方位角（°），
    用于按真实朝南判定落地窗；storey 为层高，用于限制窗顶高度。
    """
    x, y, u, v = rect
    privacy = _use(name) in ('bath', 'wc', 'storage', 'hall', 'corridor', 'laundry')
    specs = [('s', (x,y),(u,y)), ('e',(u,y),(u,v)), ('n',(x,v),(u,v)), ('w',(x,y),(x,v))]
    for side, a, b in specs:
        wall = LineString([a, b]).intersection(facade)
        for obstacle in doors:
            wall = wall.difference(obstacle)
        spans = [wall] if wall.geom_type == 'LineString' else list(getattr(wall, 'geoms', ()))
        span = max((seg for seg in spans if seg.geom_type == 'LineString'), key=lambda seg: seg.length, default=None)
        minimum = .55 if privacy else .72
        if span is None or span.length < minimum + .36:
            continue
        spec = _window_tier(name, side, north, policy, storey)
        fitted = min(span.length - .36, spec['cap'], max(minimum, span.length * spec['share']))
        cx, cy = span.centroid.coords[0]
        # Keep the entire reveal on the room's clear face, including at outside
        # corners. Do not move a clear window just to centre it on a shorter span.
        if net_rect is not None:
            axis = 0 if side in ('n', 's') else 1
            low = max(span.bounds[axis] + .18, net_rect[axis] + .04)
            high = min(span.bounds[axis + 2] - .18, net_rect[axis + 2] - .04)
            fitted = min(fitted, high - low)
            if fitted < minimum - EPS:
                continue
            center = min(high - fitted/2, max(low + fitted/2, (cx, cy)[axis]))
            if axis == 0:
                cx = center
            else:
                cy = center
        half = fitted/2
        if side in ('s', 'n'):
            inner = cy + EXTERIOR_WALL if side == 's' else cy - EXTERIOR_WALL
            at = [cx-half, min(cy, inner), cx+half, max(cy, inner)]
        else:
            inner = cx + EXTERIOR_WALL if side == 'w' else cx - EXTERIOR_WALL
            at = [min(cx, inner), cy-half, max(cx, inner), cy+half]
        window = {'type': 'window', 'at': [round(value, 3) for value in at],
                  'sill': spec['sill'], 'head': spec['head'], 'tier': spec['tier']}
        area = fitted * max(0.0, spec['head'] - spec['sill'])
        if style_key == 'european':
            window['arch'] = True
        if style_key == 'suzhou':
            window['lattice'] = True
        if spec['sill'] < .9 - EPS:
            window['guard_m'] = WINDOW_GUARD_HEIGHT
        if spec['sill'] < .5 or area > 1.5:
            window['safety_glass'] = True
        yield side, window


def _is_outside_door(door, side, boundary):
    x0, y0, x1, y1 = door[0]
    span = {'s': [(x0, y0), (x1, y0)], 'n': [(x0, y1), (x1, y1)],
            'e': [(x1, y0), (x1, y1)], 'w': [(x0, y0), (x0, y1)]}[side]
    line = LineString(span)
    return list(line.centroid.coords[0]) if boundary.buffer(.004).covers(line) else None


def _doors(rects, shell, entrance_idx, names, stair_idx=None, stairs=None, accessible=False, net=None):
    """Open private rooms to the circulation tree without using them as passages."""
    graph = _adjacency(rects, shell)
    neighbors = {}
    for (i, j), info in list(graph.items()):
        if net:
            orientation, a, b, pos = info
            axis = 0 if orientation == 'h' else 1
            low = max(a, net[i]['rect'][axis], net[j]['rect'][axis])
            high = min(b, net[i]['rect'][axis+2], net[j]['rect'][axis+2])
            if high - low < DOOR_MIN_WIDTH - EPS:
                del graph[(i, j)]
                continue
            info = graph[(i, j)] = (orientation, low, high, pos)
        if stair_idx in (i, j):
            other = j if i == stair_idx else i
            if _use(names[other]) not in ('hall', 'corridor') or not stairs:
                continue
            info = landing_span(info, stairs, DOOR_WIDTH)
            if info is None:
                continue
        neighbors.setdefault(i, []).append((j, info))
        neighbors.setdefault(j, []).append((i, info))
    parent = {entrance_idx: None}
    queue = deque([entrance_idx])
    while queue:
        cur = queue.popleft()
        for nxt, info in neighbors.get(cur, []):
            if nxt in parent or _use(names[nxt]) not in CIRCULATION:
                continue
            parent[nxt] = (cur, info)
            queue.append(nxt)
    public = set(parent)
    # Allow attached storage/service rooms, while keeping toilets and bedrooms off through routes.
    for _ in range(len(names)):
        for child in range(len(names)):
            if child in public or _use(names[child]) in CIRCULATION:
                continue
            approach = [(i, span) for i, span in neighbors.get(child, [])
                        if i in public and (_use(names[child]) != 'bedroom' or
                           (_use(names[i]) in CIRCULATION and i != stair_idx and span[2]-span[1]>=DOOR_WIDTH-EPS)) and
                        (names[i] == '主卧' if names[child] in ('主卫','套内衣帽间')
                         else _use(names[i]) == 'bedroom' if names[child] == '卧内衣帽间'
                         else names[i] not in ('套内衣帽间','卧内衣帽间') and _use(names[i]) not in ('bath', 'wc', 'bedroom'))]
            if approach:
                def parent_rank(item):
                    # 入口优先接交通空间（客餐厅/走廊/过道/门厅/楼梯间）；主卫仍接主卧
                    if names[child] == '主卫' and names[item[0]] == '主卧':
                        return (0, item[1][1] - item[1][2])
                    return (_use(names[item[0]]) not in CIRCULATION, item[1][1] - item[1][2])
                parent[child] = min(approach, key=parent_rank)
                public.add(child)
    doors, passages = [], []
    open_pairs = set()
    for (i, j), (orientation, a, b, pos) in graph.items():
        if i not in parent or j not in parent:
            continue
        if _use(names[i]) not in OPEN_PLAN or _use(names[j]) not in OPEN_PLAN:
            continue
        half = PARTITION / 2
        at = [a, pos-half, b, pos+half] if orientation == 'h' else [pos-half, a, pos+half, b]
        passages.append({'at': [round(value, 3) for value in at], 'rooms': [i, j], 'open_plan': True})
        open_pairs.add((i, j))
    for child, entry in parent.items():
        if entry is None:
            continue
        parent_idx, info = entry
        if (min(child, parent_idx), max(child, parent_idx)) in open_pairs:
            continue
        orientation, a, b, pos = info
        use = _use(names[child])
        # 小房间（卫生间/储藏/家政/衣帽）采用较窄门洞（0.8m）并优先向走道外开，
        # 使门扇扇形不占用房间内可用面积；实在放不下家具时 app 层会把该门改为平移门。
        small_room = use in ('bath', 'wc', 'storage', 'laundry') or '衣帽' in names[child]
        want = DOOR_WIDTH_BY_USE.get(use, 0.8 if small_room else DOOR_WIDTH)
        width = want if use=='bedroom' else min(want, max(DOOR_MIN_WIDTH, b - a - .02))
        p_dir = _parent_dir(orientation, rects[child], rects[parent_idx], pos)
        if small_room:
            # On narrow passages, first try opening into the service room.
            # The furnishing pass can still choose a sliding leaf when needed.
            enters_passage = _use(names[parent_idx]) in ('hall', 'corridor')
            r = net[parent_idx]['rect'] if net else rects[parent_idx]
            across = r[3]-r[1] if orientation == 'h' else r[2]-r[0]
            if not enters_passage or across - width >= .6:
                p_dir = {'n': 's', 's': 'n', 'e': 'w', 'w': 'e'}[p_dir]
        bias = None
        if names[child] == '厨房':
            # Put the door opposite the outside wall, where a cabinet run can fit.
            side = 'w' if orientation == 'h' else 's'
            bias = 'end' if _on_shell(rects[child], shell, side) else 'start'
        at, hinge, opens = _door(orientation, a, b, pos, p_dir, bias, width)
        if _use(names[parent_idx]) in CIRCULATION and _use(names[child]) in CIRCULATION:
            passages.append({'at': at, 'rooms': [parent_idx, child]})
        else:
            entry = {"type": "door", "at": at, "hinge": hinge, "opens": opens, 'rooms': [parent_idx, child]}
            if use in ('bath', 'wc'):
                x0, y0, x1, y1 = rects[child]
                # 厕所过小或适老化：用平移门（不扫掠室内，留出开门空间）
                if accessible or min(x1 - x0, y1 - y0) < 1.7 - EPS or (x1 - x0) * (y1 - y0) < 4 - EPS:
                    entry['operation'] = 'sliding'
            # Balcony / sunroom / terrace doors are clearer and less obstructive as
            # glazed sliding doors; keep the same opening width and all access checks.
            if any(term in names[room_index]
                   for room_index in (parent_idx, child) for term in GLASS_SLIDING_ROOM_TERMS):
                entry['operation'] = 'sliding'
                entry['glazed'] = True
            doors.append(entry)
    return doors, passages, parent


def _polygon_bbox(polygon):
    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    return [min(xs), min(ys), max(xs), max(ys)]


def _split_bedroom(level):
    shell = level['shell']
    rooms = level['rooms']
    public = [(r['x'], r['y'], r['x']+r['w'], r['y']+r['d']) for r in rooms
              if r['name'] != '楼梯间' and _use(r['name']) in ('living', 'dining', 'hall', 'corridor')]
    for room in sorted(rooms, key=lambda r: -r['w']*r['d']):
        if _use(room['name']) != 'bedroom' or room['name'] == '主卧':
            continue
        x, y, w, d = (room[k] for k in ('x', 'y', 'w', 'd'))
        for half_w, half_d in ((w/2, d), (w, d/2)):
            if min(half_w, half_d) < 2.7 or (half_w-.35)*(half_d-.35) < 8:
                continue
            a = (x, y, x+half_w, y+half_d)
            b = (x+w-half_w, y+d-half_d, x+w, y+d)
            if any(not any(_on_shell(rect, shell, side) for side in 'nsew') or
                   not any(i == 0 for i, _ in _adjacency([rect, *public], shell)) for rect in (a,b)):
                continue
            room.update(w=half_w, d=half_d)
            rooms.append({'name': '次卧', 'func': '卧室', 'x': b[0], 'y': b[1], 'w': half_w, 'd': half_d})
            return True
    return False


def room_rect(room):
    x, y, w, d = (room[key] for key in ('x', 'y', 'w', 'd'))
    return (x, y, x+w, y+d)


def room_at(room, name, rect, **extra):
    a, b, c, d = rect
    return {**room, 'name': name, 'func': '卧室' if _use(name) == 'bedroom' else name,
            'x': a, 'y': b, 'w': c-a, 'd': d-b, **extra}


def suite_options(level, index):
    """Carve a private bath from either end of the bedroom, nearest the shared bath first."""
    room = level['rooms'][index]
    x, y, u, v = room_rect(room)
    span = 1.85
    cuts = [((x+span,y,u,v),(x,y,x+span,v)), ((x,y,u-span,v),(u-span,y,u,v)),
            ((x,y+span,u,v),(x,y,u,y+span)), ((x,y,u,v-span),(x,v-span,u,v))]
    wet = [box(*room_rect(r)) for r in level['rooms'] if r['name'] == '卫生间']
    cuts.sort(key=lambda pair: min((shape.distance(box(*pair[1])) for shape in wet), default=0))
    for sleeping, bath in cuts:
        a, b, c, d = sleeping
        if min(c-a,d-b) < 2.75 or (c-a-.1)*(d-b-.1) < MASTER_MIN_AREA:
            continue
        rooms = level['rooms'][:]
        rooms[index] = room_at(room, '主卧', sleeping)
        rooms.append(room_at(room, '主卫', bath))
        yield {**level, 'rooms': rooms}


def secondary_room_splits(level, footprint, index, extra_name):
    """Offer direct access or a short shared passage inside an oversized room."""
    rooms = level['rooms']
    room = rooms[index]
    boxes = [box(*room_rect(r)) for r in rooms]
    original = boxes[index]
    public = [shape.bounds for room, shape in zip(rooms, boxes)
              if room['name'] != '楼梯间' and _use(room['name']) in CIRCULATION]

    def has_access(rect, paths):
        return any(i == 0 for i, _ in _adjacency([rect, *paths], level['shell']))

    x, y, u, v = original.bounds
    x0, y0, x1, y1 = footprint.bounds
    rectangles = [original]
    if not level.get('room_extension'):
        for strip in (box(x0, y, x1, v), box(x, y0, u, y1)):
            candidate = footprint.intersection(strip).envelope
            if (candidate.area > original.area+.01 and footprint.buffer(EPS).covers(candidate)
                    and not any(other.intersection(candidate).area > EPS for i, other in enumerate(boxes) if i != index)):
                rectangles.append(candidate)
    for rectangle in rectangles:
        x, y, u, v = rectangle.bounds
        width = 1.25
        partitions = [
            ((x,y,u,v), None, 'x'), ((x,y,u,v), None, 'y'),
            ((x,y+width,u,v), (x,y,u,y+width), 'x'),
            ((x,y,u,v-width), (x,v-width,u,v), 'x'),
            ((x+width,y,u,v), (x,y,x+width,v), 'y'),
            ((x,y,u-width,v), (u-width,y,u,v), 'y'),
        ]
        for (a,b,c,d), passage, axis in partitions:
            if c <= a or d <= b or (passage and not has_access(passage, public)):
                continue
            mid_x, mid_y = (a+c)/2, (b+d)/2
            halves = ((a,b,mid_x,d),(mid_x,b,c,d)) if axis == 'x' else ((a,b,c,mid_y),(a,mid_y,c,d))
            paths = [passage] if passage else public
            if any(min(rect[2]-rect[0], rect[3]-rect[1]) < 2.75 or not has_access(rect, paths) for rect in halves):
                continue
            split_rooms = rooms[:]
            split_rooms[index] = room_at(room, room['name'], halves[0], extended=True, split_room=True)
            split_rooms.append(room_at(room, extra_name, halves[1], extended=True, split_room=True))
            if passage:
                split_rooms.append(room_at({}, '过道', passage, extended=True, split_room=True))
            proposal = {**level, 'rooms':split_rooms}
            if not original.equals(rectangle):
                proposal['room_extension'] = {'to':list(rectangle.bounds)}
            yield proposal, (index, len(rooms))


def decompose_L(polygon):
    """L 形地块（外接矩形缺一个角）→ (主矩形, 副矩形)。返回 None 若非标准 L 形。
    主矩形放主要房间，副矩形（L 形凸出的小臂）放露台/储藏/车库。"""
    x0, y0, x1, y1 = _polygon_bbox(polygon)
    inner_x = sorted({round(p[0], 3) for p in polygon if x0 + 0.01 < p[0] < x1 - 0.01})
    inner_y = sorted({round(p[1], 3) for p in polygon if y0 + 0.01 < p[1] < y1 - 0.01})
    if len(inner_x) != 1 or len(inner_y) != 1:
        return None
    gx, gy = inner_x[0], inner_y[0]
    pts = {(round(p[0], 3), round(p[1], 3)) for p in polygon}
    has_ne = (round(x1, 3), round(y1, 3)) in pts
    has_nw = (round(x0, 3), round(y1, 3)) in pts
    has_se = (round(x1, 3), round(y0, 3)) in pts
    if not has_ne:
        return [x0, y0, x1, gy], [x0, gy, gx, y1]
    if not has_nw:
        return [x0, y0, x1, gy], [gx, gy, x1, y1]
    if not has_se:
        return [x0, gy, x1, y1], [x0, y0, gx, gy]
    return [x0, gy, x1, y1], [gx, y0, x1, gy]


def generate_layout(floors, W, D, household=4, elderly=True, courtyard=True, parking=True, *,
                    front_share=.52, storey=3.2, separate_dining=True, accessible=False,
                    extra_rooms=None, program_plan=False, bath_preference=True, side_core=False):
    """Place full-height aligned traffic and wet zones before allocating front and rear rooms."""
    extra_rooms = extra_rooms or []
    storage_name = "农具储藏" if "储藏间" in extra_rooms else "家政储藏"
    study = next((name for name in ("书房", "茶室", "佛堂", "棋牌室", "影音室") if name in extra_rooms), None)
    W, D = round(float(W), 4), round(float(D), 4)
    if W < 4.5 or D < 6.0 or floors < 1:
        raise ValueError("拟建体块尺寸过小，无法形成带走廊的合理布局。")
    stair_w = 2.35
    hall_end = 3.75 if accessible else 3.55
    available_wet = max(0.0, W - hall_end)
    # Prefer a usable shared bathroom (net about 5㎡) when the plan can still
    # keep a circulation strip; narrow plans keep the previous 1.65m wet strip.
    bath_width_target = (SINGLE_STOREY_BATH_PREFERRED_WIDTH_M if floors == 1
                         else SHARED_BATH_PREFERRED_WIDTH_M) if bath_preference else 1.65
    wet_w = min(bath_width_target,
                max(1.65, available_wet - 1.2)) if available_wet >= 1.8 else min(1.65, available_wet)
    wide_front = W >= 7.2
    # 单层宽前脸按三带布置（前带+餐厅带+后带）需要更深交通带；进深不足时退化为两带客餐共享
    if floors == 1 and wide_front and D < 8.6:
        wide_front = False
    band = round(max(4.2, 2.15 + (ceil(storey / .37) - 1) * .26), 3) if floors > 1 else (4.0 if wide_front else 2.2)
    # Narrow multi-level layouts share a full-depth wet strip. Widen the
    # hall by one module only if that brings the net bath into the target band.
    if bath_preference and floors > 1 and not wide_front:
        wet_depth = band - PARTITION
        wet_width = W - hall_end - EXTERIOR_WALL - PARTITION/2
        reduced = wet_width - .30
        if (wet_width*wet_depth > 8 + 1e-8 and reduced >= 1.5
                and BATHROOM_MIN_PREFERENCE_M2 <= reduced*wet_depth <= 8):
            hall_end = round(hall_end + .30, 3)
    # A deeper landing absorbs residual depth without stretching either bedroom.
    long_strip = floors>1 and not wide_front and front_share>=.60 and D>=14
    if long_strip:
        band += .30
    room_depth = D - band
    # With two outside faces, a 3.55 m × 2.80 m corner is only 7.84 m² clear.
    front_min = 2.85 if wide_front and elderly else 2.8
    front = round(min(4.1, max(front_min, room_depth * (front_share if wide_front else front_share - .16))), 3)
    rear = round(front + band, 3)
    if not side_core and rear >= D - 0.9:
        if floors == 1:
            wide_front, band = False, 2.6
            room_depth = D - band
            front = round(min(4.1, max(2.55, room_depth * (front_share - .16))), 3)
            rear = round(front + band, 3)
        if rear >= D - 0.9:
            raise ValueError("连续进深无法同时布置楼梯平台、居室和后侧服务空间。")
    # Enlarge the vertically aligned shared bathrooms only when the wet strip
    # was widened; leave the existing compact wet-zone fallback untouched.
    if bath_preference and wet_w >= 2.0:
        bath_depth_target = (SINGLE_STOREY_BATH_PREFERRED_DEPTH_M if floors == 1
                             else SHARED_BATH_PREFERRED_DEPTH_M)
        bath_depth = min(bath_depth_target, max(1.65, band - 1.5))
    else:
        bath_depth = 1.8 if floors > 1 else 1.65
    # Wide frontage beyond the west stair/corridor reach needs an upper-floor branch corridor.
    # Keep bedroom counts tied to the household instead of adding two extra bedrooms per upper floor.
    required_bedrooms = max(1, household - 1)
    wide_upper_plan = floors > 1 and wide_front and (D >= 10.0 or program_plan)
    bedroom_plan = None
    if wide_upper_plan:
        upper_floors = floors - 1
        ground_bedrooms = 1 if elderly else 0
        upper_budget = max(upper_floors, required_bedrooms - ground_bedrooms)
        base, remainder = divmod(upper_budget, upper_floors)
        bedroom_plan = [base + (1 if index < remainder else 0) for index in range(upper_floors)]
    levels = []
    for level in range(1, floors + 1):
        ground = level == 1
        planned_bedrooms = bedroom_plan[level - 2] if bedroom_plan is not None and level > 1 else None
        rooms = []

        def add(name, x0, y0, x1, y1, use=None):
            if x1 - x0 <= .15 or y1 - y0 <= .15:
                return
            rooms.append({"name": name, "x": x0, "y": y0, "w": round(x1-x0, 4),
                          "d": round(y1-y0, 4), "func": use or name})

        if side_core:
            # Two parallel strips, continuous hall. One landing per storey, stacked wet rooms.
            if floors < 2 or W-hall_end < 2.75 or D < band+.25+1.55:
                raise ValueError("侧置楼梯、卫生间或居室的连续净尺寸不足")
            span=W-hall_end-.35
            left_room=elderly and span<5.8 and D>=band+.25+4.95
            front_kitchen=elderly and not left_room and 3.7<=span<5.8 and D>=band+.25+4.2
            base=3.15 if left_room else 2.4 if front_kitchen else 0
            split=round(min(base+3.6,D-band-.25),3)
            if D-split>band+1.75:
                split=round(D-band-.25,3)
                add("家政储藏",0,base,stair_w,split-2.7)
                base=split-2.7
            if left_room:
                add("老人房" if ground else study or "书房",0,0,hall_end,3.15)
            if front_kitchen:
                add("厨房" if ground else "衣帽间",0,0,hall_end,2.4)
            add("楼梯间",0,split,stair_w,D,"竖向交通")
            add("走廊",stair_w,3.15 if left_room else 2.4 if front_kitchen else 0,hall_end,D,"连续交通")
            add("卫生间",0,base,stair_w,split,"卫浴对位")
            if ground:
                back=round(min(D-2.15,max(3.0,D-.35-min(3.1,10/span))),3)
                edge=W
                if front_kitchen:
                    back=round(D-3.6,3)
                if span>=5.8 and D>=7.4:
                    back=round(D-min(4.1,max(3.15,D*.42)),3)
                if elderly and span >= 5.8 and back >= 3.15:
                    # Reserve a usable living bay before widening the elder bedroom.
                    depth=back-.35
                    minimum=max(2.7,9/depth)
                    available=span-.1-max(3.3,16/depth)
                    target=min(4.2,20/depth,max(3.0,15/depth,depth/1.55))
                    trial=min(available,.3*ceil(target/.3-1e-6))
                    net_elder=trial if trial>minimum and trial*depth<=20 and trial<=1.55*depth else minimum
                    edge=round(W-.35-net_elder,3)
                    add("老人房",edge,0,W,back,"卧室")
                divide=round(hall_end+min(span*.48, .1+12/max(.2,D-back-.35),edge-hall_end-1.1),3)
                if front_kitchen:
                    add("客餐厅",hall_end,0,W,back)
                    add("老人房",hall_end,back,W,D,"卧室")
                elif span>=5.8 and D>=7.4 and divide-hall_end>=2.25:
                    add("客厅",hall_end,0,edge,back)
                    add("厨房",hall_end,back,divide,D)
                    add("餐厅",divide,back,W,D)
                else:
                    add("客餐厅",hall_end,0,edge,back,"客餐共享")
                    add("厨房",hall_end,back,W,D)
            elif span>=7.65 and D>=8.7:
                aisle=1.35 if accessible else 1.2
                front_end=round((D-aisle)*.53,3)
                middle=round(hall_end+.1+max(16.1/(front_end-.35),span*.55),3)
                if W-middle<2.75:
                    raise ValueError("横向过道两侧开间不足")
                add("主卧" if level==2 else "次卧",hall_end,0,middle,front_end,"卧室")
                add(study or "书房",middle,0,W,front_end)
                add("过道",hall_end,front_end,W,front_end+aisle,"卧室公共通道")
                rear_edge=round(hall_end+span*.5,3)
                add("次卧" if household-1>2*(level-2)+2+int(elderly) else "多功能房",hall_end,front_end+aisle,rear_edge,D)
                add("次卧" if household-1>2*(level-2)+1+int(elderly) else "家庭起居室",rear_edge,front_end+aisle,W,D)
            else:
                master=level==2
                divider=round(min(D-2.8,max(D/2,.37+(16 if master else 10)/span)),3)
                if master and span*(divider-.35)<16 and span*(D-.6)<=30:
                    add("主卧",hall_end,0,W,D,"卧室")
                else:
                    add("主卧" if master else "次卧",hall_end,0,W,divider,"卧室")
                    second=(household-1) > 2*(level-2)+1+int(left_room or front_kitchen or (elderly and span>=5.8))
                    add("次卧" if second else study or "书房",hall_end,divider,W,D)
            levels.append(dict(name=["一层","二层","三层","四层"][level-1] if level<=4 else f"{level}层",
                               shell=[0,0,W,D],rooms=rooms))
            continue
        if floors > 1:
            add("楼梯间", 0, front, stair_w, rear, "竖向交通")
            add("走廊", stair_w, front, hall_end, rear, "连续交通")
        else:
            add("门厅", 0, front, hall_end, rear, "连续交通")

        bedroom = ("老人房" if elderly else "主卧") if ground else "主卧"
        if wide_front:
            if ground:
                if elderly:
                    add("老人房", 0, 0, hall_end, front, "卧室")
                front_edge = hall_end if elderly else 0
                if floors == 1 and not elderly:
                    bedroom_width = round(.38 + MASTER_MIN_AREA / (front-.35), 3)
                    if W - bedroom_width >= 3.6:
                        add("主卧", 0, 0, bedroom_width, front, "卧室")
                        front_edge = bedroom_width
                add("客厅" if separate_dining else "客餐厅", front_edge, 0, W, front)
            else:
                if bedroom_plan is not None:
                    needed = .38 + MASTER_MIN_AREA / (front-.35)
                    suite_width = min(W-3.05, .38+23/(front-.35), 2.5*(front-.35)+.35)
                    front_division = (round(max(needed, suite_width), 3) if W - needed >= 3.05
                                      else round(min(max(needed, hall_end), max(hall_end, W - 2.4)), 3))
                    add("主卧", 0, 0, front_division, front, "卧室")
                    if planned_bedrooms >= 2:
                        add("次卧", front_division, 0, W, front, "卧室")
                    else:
                        add("衣帽间", front_division, 0, W, front)
                else:
                    front_division = hall_end
                    if level == 2:
                        needed = .38 + MASTER_MIN_AREA / (front-.35)
                        if W - needed >= 3.05:
                            suite_width = min(W-3.05, .38+23/(front-.35), 2.5*(front-.35)+.35)
                            front_division = round(max(needed, suite_width), 3)
                    add("主卧", 0, 0, front_division, front, "卧室")
                    add("次卧", front_division, 0, W, front, "卧室")
            wet_line = round(rear - min(bath_depth, band * .72), 3)
            mid_right = W
            if bedroom_plan is not None and level > 1:
                candidate_right = W - (wet_w + 1.05)
                mid_right = candidate_right if candidate_right - hall_end >= 1.5 else hall_end
            mid_beds = 0
            rear_master = 0
            if ground and floors == 1 and elderly and D - rear >= 3.1:
                needed = max(hall_end+1.1, .38+MASTER_MIN_AREA/(D-rear-.35))
                if W-1.3-needed >= 2.7 and W-wet_w-needed >= 1.1:
                    rear_master = round(needed, 3)
            # Carry the landing hall to the second front door. A corner is not a passage.
            branch = False
            if not ground and front_division > hall_end - 1.02:
                end = round(front_division + (1.35 if accessible else 1.2), 4)
                if end > W - .35:
                    end = W
                end = min(end,W)
                add("过道",hall_end,front,end,wet_line,"卧室公共通道")
                if W-end >= 1.25:
                    width, depth = W-end-.35, wet_line-front-.1
                    need = (planned_bedrooms or 0)>2 or household >= (6 if elderly else 4)
                    bed = need and min(width,depth)>=2.4 and width*depth>=8
                    add("次卧" if bed else (study or "书房") if width*depth>=6 else "储藏",
                        end,front,W,wet_line)
                    mid_beds=int(bed)
                elif end < W:
                    rooms[-1]['w']=round(W-hall_end,4)
                branch=True
            if ground:
                add("餐厅" if separate_dining else "入户门厅", hall_end, front, W, wet_line)
            elif not branch:
                if bedroom_plan is not None:
                    remaining_bedrooms = max(0, planned_bedrooms - 2)
                    if (remaining_bedrooms > 0 and mid_right - hall_end >= 2.7
                            and (mid_right - hall_end) * (wet_line - front) >= 8):
                        mid_beds = 1
                    if mid_beds:
                        add("次卧", hall_end, front, mid_right, wet_line, "卧室")
                    elif mid_right - hall_end >= 3.6:
                        mid_half = round((mid_right - hall_end) / 2, 3)
                        add((study or "书房") if level == 2 else "多功能房",
                            hall_end, front, hall_end + mid_half, wet_line)
                        add("储藏", hall_end + mid_half, front, mid_right, wet_line)
                    elif mid_right - hall_end >= 1.5:
                        mid_area = (mid_right - hall_end) * (wet_line - front)
                        if mid_area >= 7:
                            add((study or "书房") if level == 2 else "多功能房",
                                hall_end, front, mid_right, wet_line)
                        else:
                            add("储藏", hall_end, front, mid_right, wet_line)
                    elif mid_right - hall_end >= 1.0:
                        add("储藏", hall_end, front, mid_right, wet_line)
                    add("过道", mid_right, front, W, wet_line, "公卫通道")
                else:
                    # 二层及以上：卧室缺口补次卧；否则分割成功能房（书房每户只一个，放二层）
                    need_extra = (not elderly and household >= 4) or (elderly and household >= 6)
                    if need_extra:
                        add("次卧", hall_end, front, W, wet_line)
                    else:
                        # 中带东侧功能房留出足够宽度给“储藏”一角贴住过道（≥0.8m 共享边），
                        # 让它在窄面宽户型里也能由过道直接进入，而不是穿书房进门。
                        mid_half = round(min((W - hall_end) / 2, max(1.8, W - wet_w - .8 - hall_end)), 3)
                        if level == 2:
                            add(study or "书房", hall_end, front, hall_end + mid_half, wet_line)
                        else:
                            add("多功能房", hall_end, front, hall_end + mid_half, wet_line)  # 三层改多功能房
                        add("储藏", hall_end + mid_half, front, W, wet_line)
            add("过道", hall_end, wet_line, W-wet_w, rear, "公卫通道")
            add("卫生间", W - wet_w, wet_line, W, rear, "卫浴对位")  # 贴东外墙，可开通风高窗
            if ground:
                if rear_master:
                    add("主卧", 0, rear, rear_master, D, "卧室")
                kitchen_end = W - 1.3
                depth = D - rear - .35
                if depth >= 2.4 and (kitchen_end-rear_master-.35)*depth > 20:
                    cut = round(max(rear_master+2.4, hall_end+1.15, rear_master+.35+13/depth), 3)
                    if kitchen_end-cut >= 2.7 and W-wet_w-cut >= 1.0:
                        add("家庭厅", cut, rear, kitchen_end, D, "起居")
                        kitchen_end = cut
                add("厨房", rear_master, rear, kitchen_end, D)
            else:
                if bedroom_plan is not None:
                    remaining_bedrooms = max(0, planned_bedrooms - 2 - mid_beds)
                    half = round((W - 1.3) / 2, 3)
                    open_terrace = (level == floors and "露台" in extra_rooms
                                    and remaining_bedrooms == 0)
                    if remaining_bedrooms > 0:
                        add("次卧", 0, rear, half, D, "卧室")
                        add("储藏", half, rear, W - 1.3, D)
                    elif open_terrace:
                        add("露台预留区", 0, rear, W, D)
                    elif level == 2:
                        add("衣帽间", 0, rear, half, D)
                        add("储藏", half, rear, W - 1.3, D)
                    else:
                        add("家庭起居室", 0, rear, W - 1.3, D)
                else:
                    if not elderly and household >= 5:
                        half = round((W - 1.3) / 2, 3)
                        add("次卧", 0, rear, half, D)  # 无老人大户型补卧室
                        add("储藏", half, rear, W - 1.3, D)
                    elif level == 2:
                        half = round((W - 1.3) / 2, 3)
                        add("衣帽间", 0, rear, half, D)  # 二层衣帽间
                        add("储藏", half, rear, W - 1.3, D)
                    else:
                        add("露台预留区" if level == floors else "家庭起居室", 0, rear, W - 1.3, D)
            top_open_terrace = (bedroom_plan is not None and level == floors and "露台" in extra_rooms
                                and max(0, planned_bedrooms - 2 - mid_beds) == 0)
            if not top_open_terrace:
                add(storage_name, W - 1.3, rear, W, D)  # 家政储藏贴东/北外墙，可开通风高窗
        else:
            # Keep the front room directly off the hall. This hall is too narrow
            # for two independent bedroom openings along the same edge.
            if ground and not elderly:
                add("客厅", 0, 0, W, front)
            else:
                add(bedroom, 0, 0, W, front, "卧室")
            # 中带：走廊 + 卫生间（卫生间占东侧剩余宽度，取消窄家政储藏避免夹缝浪费）
            add("卫生间", hall_end, front, W, rear, "卫浴对位")
            if ground:
                kitchen_edge = round(max(2.0, min(stair_w, .35 + 13 / max(.1, D-rear-.35))), 3)
                add("厨房", 0, rear, kitchen_edge, D)
                add("客餐厅", kitchen_edge, rear, W, D, "客餐共享")
            else:
                name = (study or "书房") if level == 2 else (
                    "露台预留区" if level == floors and "露台" in extra_rooms else "多功能房")
                add(name, 0, rear, W, D)
        levels.append({"name": ["一层", "二层", "三层", "四层"][level - 1] if level <= 4 else f"{level}层",
                       "shell": [0, 0, W, D], "rooms": rooms})
    missing = max(1, household - 1) - sum(_use(room['name']) == 'bedroom'
                                         for level in levels for room in level['rooms'])
    convertible = {'多功能房', '家庭起居室', '储藏', '衣帽间', '家政储藏', '书房', '露台预留区'}
    for level in reversed(levels[1:]):
        for room in sorted(level['rooms'], key=lambda r: (r['name'] in extra_rooms, -r['w']*r['d'])):
            if missing <= 0:
                break
            if room['name'] == '露台预留区' and '露台' in extra_rooms:
                # 用户明确要求的露台不得在卧室数量兜底时被悄悄改成卧室。
                continue
            x, y, w, d = (room[k] for k in ('x', 'y', 'w', 'd'))
            if (room['name'] in convertible and min(w, d) >= 2.7 and (w-.35)*(d-.35) >= 8
                    and min(abs(x), abs(y), abs(x+w-W), abs(y+d-D)) < .001):
                room.update(name='次卧', func='卧室')
                missing -= 1
    for level in reversed(levels):
        while missing > 0 and _split_bedroom(level):
            missing -= 1
    return levels


def build_design(title, levels_data, site=None, footprint=None, entrance=None, eave=None, north=None, secondary_yard=None,
                 *, only_level=None, accessible=False, entry_reachable=None, window_policy='standard',
                 style_key='xinzhongshi'):
    """levels_data: [{name, shell, rooms:[{name,x,y,w,d,func}]}] → design.json 结构。
    site 可选：{"boundary": 用地红线多边形, "street_side": 街道侧, "setbacks": 逐边退线}，
    传入后引擎会画总平面图（用地红线 + 建筑 + 退线）并做退线检查。"""
    project = {
        "schema_version": 1,
        "project": {"title": title or "农房方案", "subtitle": "建筑概念设计",
                    "stage": "Concept design - not for construction", "revision": "A"},
        "building": {"exterior_wall": EXTERIOR_WALL, "partition": PARTITION,
                     "roof": {"type": "gable", "pitch": 30, "overhang": 0.5}},
        "levels": [],
    }
    if site:
        project["site"] = site
    exterior = footprint
    edge_tolerance = exterior.boundary.buffer(EPS) if exterior is not None else None
    storey = eave / len(levels_data) if eave is not None else 3.2
    for index, level in enumerate(levels_data):
        if only_level is not None and index != only_level:
            continue
        rects = []
        names = []
        for room in level["rooms"]:
            rects.append([room["x"], room["y"], room["x"] + room["w"], room["y"] + room["d"]])
            names.append(room["name"])
        shell = level.get("shell") or _shell(rects)
        sx0, sy0, sx1, sy1 = shell

        # 房间 rect 缩进（外墙 0.3，隔墙 0.05）
        rooms = []
        for rect, name, raw in zip(rects, names, level['rooms']):
            x0, y0, x1, y1 = rect
            shrunk = [
                x0 + (0 if abs(x0 - sx0) > EPS else EXTERIOR_WALL) + (0 if abs(x0 - sx0) < EPS else PARTITION / 2),
                y0 + (0 if abs(y0 - sy0) > EPS else EXTERIOR_WALL) + (0 if abs(y0 - sy0) < EPS else PARTITION / 2),
                x1 - (0 if abs(x1 - sx1) > EPS else EXTERIOR_WALL) - (0 if abs(x1 - sx1) < EPS else PARTITION / 2),
                y1 - (0 if abs(y1 - sy1) > EPS else EXTERIOR_WALL) - (0 if abs(y1 - sy1) < EPS else PARTITION / 2),
            ]
            if raw.get('extended') and exterior is not None:
                spans = [LineString([a,b]) for a,b in (((x0,y0),(x0,y1)), ((x0,y0),(x1,y0)),
                                                       ((x1,y0),(x1,y1)), ((x0,y1),(x1,y1)))]
                boundary = edge_tolerance if raw.get('split_room') else exterior.boundary
                pads = [EXTERIOR_WALL if boundary.intersection(span).length > .01
                        else PARTITION/2 for span in spans]
                shrunk = [x0 + pads[0], y0 + pads[1], x1 - pads[2], y1 - pads[3]]
            rooms.append({"name": name, "rect": [round(v, 3) for v in shrunk],
                          "use": _use(name), "circulation": _use(name) in CIRCULATION,
                          "label_at": _label(shrunk)})

        walls = _walls(rects, shell, names)
        stair_idx = next((i for i, name in enumerate(names) if name == '楼梯间'), None)
        stairs = stair_geometry(rooms[stair_idx]['rect'], storey) if stair_idx is not None and len(levels_data) > 1 else None

        # Prefer a door from circulation or shared space, keeping bedrooms off the access route.
        boundary = (exterior if exterior is not None else box(*shell)).boundary
        entry_point = None
        entrance_idx = stair_idx if stair_idx is not None else 0
        openings = []
        if index == 0:
            preferred = (entrance or 'south')[0]
            rank = {'hall': 0, 'corridor': 1, 'living': 2, 'dining': 3}
            ordered = sorted((i for i, name in enumerate(names) if i != stair_idx and _use(name) in rank),
                             key=lambda i: rank[_use(names[i])])
            choices = []
            for side in dict.fromkeys((preferred, 's', 'e', 'n', 'w')):
                for i in ordered:
                    door = _entrance_door(rects[i], shell, side, rooms[i]['rect'])
                    point = _is_outside_door(door, side, boundary) if door else None
                    if point is not None:
                        choices.append((side,i,door,point))
            if choices:
                chosen = next((c for c in choices if not entry_reachable or entry_reachable(c[0],c[3])), choices[0])
                side,entrance_idx,door,entry_point = chosen
                openings.append({"type":"door", "at":door[0], "hinge":door[1], "opens":door[2],
                                 "facade":side, "rooms":[entrance_idx]})
        doors, passages, connected = _doors(rects, shell, entrance_idx, names, stair_idx, stairs,
                                            accessible=accessible, net=rooms)
        openings.extend(doors)
        if index == 0 and entry_point is not None and secondary_yard is not None:
            kitchen = next((i for i, name in enumerate(names) if _use(name) == 'kitchen' and i in connected), None)
            main_side = openings[0]['facade']
            if kitchen is not None:
                for side, (dx, dy) in (('n', (0, 1)), ('e', (1, 0)), ('w', (-1, 0)), ('s', (0, -1))):
                    if side == main_side:
                        continue
                    door = _entrance_door(rects[kitchen], shell, side, rooms[kitchen]['rect'])
                    point = _is_outside_door(door, side, boundary) if door else None
                    if point is None:
                        continue
                    x, y = point
                    x0, y0 = x + .6*dx, y + .6*dy
                    if secondary_yard.buffer(.001).covers(box(x0-.6, y0-.6, x0+.6, y0+.6)):
                        openings.append({"type": "door", "at": door[0], "hinge": door[1], "opens": door[2],
                                         "facade": side, "rooms": [kitchen], "access_role": "secondary",
                                         "entry_point": point})
                        break
        exposed = boundary.buffer(.004)
        reserved = [box(*op['at']).buffer(.16, join_style='mitre') for op in openings if op.get('facade')]
        for i, (rect, name) in enumerate(zip(rects, names)):
            use = _use(name)
            if '露台' in name and '阳台' not in name:
                continue  # 开敞露台外围设临空防护，不生成悬空外窗。
            available = list(exterior_openings(rect, name, exposed, reserved,
                                               policy=window_policy, north=north, storey=storey,
                                               style_key=style_key, net_rect=rooms[i]['rect']))

            def priority(item):
                side, window = item
                a,b,c,d = window['at']
                exposed_width = max(c-a, d-b)
                if north is None or use not in ('living','bedroom'):
                    return exposed_width
                bearing = (north + dict(n=0, e=90, s=180, w=270)[side]) % 360
                return exposed_width + SUN_WINDOW_WEIGHT * (1-abs(bearing-180)/180)

            available.sort(key=priority, reverse=True)
            count = 2 if use in ('living', 'bedroom','sunroom') else 1
            for side, window in available[:count]:
                openings.append({**window, 'facade': side, 'room': i})

        footprint = [[sx0, sy0, sx1, sy1]]
        extra = level.get("extra_rect")
        if extra and len(extra) == 4:
            footprint.append(list(extra))
        entry = {
            "id": f"F{index + 1}",
            "name": level.get("name") or f"{index + 1}层",
            "elevation": index * storey,
            "height": storey,
            "footprint": footprint,
            "rooms": rooms,
            "walls": [[round(v, 4) for v in w] for w in walls],
            "openings": openings,
            "passages": passages,
        }
        if entry_point is not None:
            entry["entrance"] = entry_point
        entry["unconnected_indices"] = [i for i in range(len(names)) if i not in connected]
        entry["unconnected_rooms"] = [name for i, name in enumerate(names) if i not in connected]
        if stairs:
            entry['stairs'] = [{**stairs, 'has_up': index < len(levels_data)-1, 'has_down': index > 0}]
        if len(levels_data) > 1:
            entry['stair_connected'] = bool(stairs and any(stair_idx in p['rooms'] for p in passages))
        project["levels"].append(entry)
    return project


if __name__ == "__main__":
    import json
    sample = [
        {"level": 1, "name": "一层", "shell": [0, 0, 8, 9], "rooms": [
            {"name": "老人房", "x": 0, "y": 0, "w": 4.2, "d": 3.7, "func": "老人卧室"},
            {"name": "门厅", "x": 4.2, "y": 0, "w": 3.8, "d": 2.0, "func": "入户"},
            {"name": "餐厨", "x": 4.2, "y": 2.0, "w": 3.8, "d": 3.4, "func": "餐厨一体"},
            {"name": "楼梯间", "x": 0, "y": 3.7, "w": 2.0, "d": 2.6, "func": "竖向交通"},
            {"name": "卫生间", "x": 2.0, "y": 3.7, "w": 2.2, "d": 2.6, "func": "卫浴"},
            {"name": "起居厅", "x": 0, "y": 6.3, "w": 8.0, "d": 2.7, "func": "家庭起居"},
        ]},
    ]
    design = build_design("农房方案 · 多户联排", sample)
    print(json.dumps(design, ensure_ascii=False, indent=2))
