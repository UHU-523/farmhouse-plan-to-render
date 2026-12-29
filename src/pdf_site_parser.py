"""农房方案图纸 PDF 解析器（副本 3D 功能配套）。

从工作台出图的矢量 PDF（concept-drawings.pdf 一类）自动提取：
  - 比例尺（图纸上的比例尺条：等距填充矩形组）
  - 院落红线（总平面页最大闭合轮廓）
  - 建筑体块（墙体填充条围成的外框与轮廓）
  - 各层平面轮廓（平面图页主体轮廓）
  - 层数（平面图页数）与建筑高度（立面页）
  - 屋顶形式（立面/剖面斜线：双坡/四坡/平顶）
  - 地点（PDF 元数据标题）→ 风貌

文字标注已转矢量曲线、无法直接读字，本解析器只依赖几何与元数据。
"""
from __future__ import annotations

import json
import math
import re
from collections import defaultdict

import pymupdf as fitz
from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize, unary_union

# 图框内框（内容区）：(57,28)-(978,813)，右侧图签栏 x>978
BOX = (57.0, 28.0, 978.0, 813.0)
# 立面/剖面水平线的倾斜容差
HLINE_TOL = 0.6

STYLE_BY_LOCATION = (
    (re.compile(r'新街'), 'xinjie'),
    (re.compile(r'萧山|杭州|浙江|浙'), 'zhedong'),
    (re.compile(r'现代|示范|安置'), 'modern'),
)


def _segments(pg):
    segs = []
    for it in pg.get_drawings():
        for sub in it['items']:
            t = sub[0]
            if t == 'l':
                _, s, e = sub
                segs.append(((s.x, s.y), (e.x, e.y)))
            elif t == 're':
                _, r, _w = sub
                x0, y0, x1, y1 = r.x0, r.y0, r.x1, r.y1
                segs += [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)),
                         ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]
            elif t == 'qu':
                _, q = sub
                for a, b in ((q.ul, q.ur), (q.ur, q.lr), (q.lr, q.ll), (q.ll, q.ul)):
                    segs.append(((a.x, a.y), (b.x, b.y)))
            elif t == 'c':
                _, s, _c1, _c2, e = sub
                segs.append(((s.x, s.y), (e.x, e.y)))
    return segs


def _closed_polys(pg, min_area=800, max_area=600000):
    segs = _segments(pg)
    lines = [LineString([a, b]) for a, b in segs if a != b]
    polys = []
    for poly in polygonize(unary_union(lines)):
        x0, y0, x1, y1 = poly.bounds
        if min_area < poly.area < max_area and x0 > BOX[0] and y0 > BOX[1] and x1 < BOX[2] and y1 < BOX[3]:
            polys.append(poly)
    polys.sort(key=lambda p: p.area, reverse=True)
    return polys


def _filled_rects(pg):
    rects = []
    for it in pg.get_drawings():
        r = it['rect']
        if it.get('fill') is not None:
            rects.append((float(r.x0), float(r.y0), float(r.x1), float(r.y1)))
    return rects


def _scale_cell(pg):
    """该页比例尺条格宽（pt），没有返回 None。"""
    rects = _filled_rects(pg)
    by_y = defaultdict(list)
    for x0, y0, x1, y1 in rects:
        if (x1 - x0) * (y1 - y0) >= 2000:
            continue
        for gy in list(by_y):
            if abs(gy - y0) < 3:
                by_y[gy].append((x0, y0, x1, y1))
                break
        else:
            by_y[y0].append((x0, y0, x1, y1))
    for gy, group in by_y.items():
        if len(group) < 3:
            continue
        group.sort()
        widths = [r[2] - r[0] for r in group]
        gaps = [group[i + 1][0] - group[i][2] for i in range(len(group) - 1)]
        heights = [r[3] - r[1] for r in group]
        if max(widths) - min(widths) < 1 and max(gaps) - min(gaps) < 1.5 and max(heights) - min(heights) < 1:
            return widths[0]
    return None


def _pick_k(cell, width_pt, lo=5.0, hi=20.0, default=None):
    """格宽可能 1m 或 2m：用参考宽度(建筑宽)落在合理区间来定该页 pt/m。"""
    if cell and width_pt:
        for metres in (2.0, 1.0):
            cand = cell / metres
            if lo <= width_pt / cand <= hi:
                return cand
    return default


def _pick_k_plan(cell, wpt, hpt):
    """平面页比例：用外轮廓宽深联合判定（农房外轮廓 5-16m 宽 × 4-14m 深）。"""
    if not cell or not wpt or not hpt:
        return None
    for metres in (2.0, 1.0):
        cand = cell / metres
        if 5.0 <= wpt / cand <= 16.0 and 4.0 <= hpt / cand <= 14.0:
            return cand
    return None


def _wall_bars(pg):
    """墙体填充条（厚 3-12pt 的长条）。"""
    bars = []
    for it in pg.get_drawings():
        r = it['rect']
        if it.get('fill') is None:
            continue
        if r.x0 > 940 or r.x1 < 60 or r.y0 < 40 or r.y1 > 700:
            continue
        w, h = r.x1 - r.x0, r.y1 - r.y0
        if (w >= 30 and 3 <= h <= 12) or (h >= 30 and 3 <= w <= 12):
            bars.append((float(r.x0), float(r.y0), float(r.x1), float(r.y1)))
    return bars


def _cluster_boxes(boxes, gap=100.0):
    items = [list(b) for b in boxes]
    out = []
    while items:
        cur = items.pop()
        merged = True
        while merged:
            merged = False
            rest = []
            for it in items:
                if not (it[0] > cur[2] + gap or it[2] < cur[0] - gap or
                        it[1] > cur[3] + gap or it[3] < cur[1] - gap):
                    cur = [min(cur[0], it[0]), min(cur[1], it[1]),
                           max(cur[2], it[2]), max(cur[3], it[3])]
                    merged = True
                else:
                    rest.append(it)
            items = rest
        out.append(cur)
    return out


def _rooms_in(pg, bbox, k, min_room_m2=1.0):
    """平面页 bbox 内的房间多边形（面积 >= 1 m2）。"""
    x0, y0, x1, y1 = bbox
    rooms = []
    for p in _closed_polys(pg):
        c = p.centroid
        if not (x0 - 2 <= c.x <= x1 + 2 and y0 - 2 <= c.y <= y1 + 2):
            continue
        if p.area / (k * k) < min_room_m2:
            continue
        rooms.append(p)
    return rooms


def _furniture_rings(segs, max_pt=100):
    """家具环检测：端点相接（±2.5pt）构成的闭合小环（AABB ≤ max_pt）→ 返回环边索引集合。

    桌子/床/柜等家具在平面图上是闭合小矩形，隔墙是长线网络不构成小环。
    """
    from collections import defaultdict
    key = lambda x, y: (round(x / 2.5), round(y / 2.5))
    adj = defaultdict(list)
    for i, (x1, y1, x2, y2) in enumerate(segs):
        adj[key(x1, y1)].append((i, key(x2, y2)))
        adj[key(x2, y2)].append((i, key(x1, y1)))
    furniture = set()
    for i, (x1, y1, x2, y2) in enumerate(segs):
        if i in furniture:
            continue
        for start, goal in ((key(x1, y1), key(x2, y2)), (key(x2, y2), key(x1, y1))):
            q = [(start, [])]
            found = None
            while q:
                node, path = q.pop(0)
                if len(path) > 8:
                    continue
                for eid, nb in adj.get(node, []):
                    if eid == i or eid in path:
                        continue
                    if nb == goal:
                        found = path + [eid]
                        break
                    q.append((nb, path + [eid]))
                if found:
                    break
            if not found:
                continue
            ring = [i] + found
            pts = [(x1, y1), (x2, y2)]
            for eid in found:
                pts.append((segs[eid][0], segs[eid][1]))
                pts.append((segs[eid][2], segs[eid][3]))
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            if max(xs) - min(xs) > max_pt or max(ys) - min(ys) > max_pt:
                break
            # 环边若是双线墙（有平行线对）则不是家具
            wall_like = 0
            for eid in ring:
                g = segs[eid]
                h = abs(g[1] - g[3]) < 2
                for j, gj in enumerate(segs):
                    if j in ring or j == eid:
                        continue
                    if h and abs(gj[1] - gj[3]) < 2:
                        gap = abs((g[1] + g[3]) / 2 - (gj[1] + gj[3]) / 2)
                    elif (not h) and abs(gj[0] - gj[2]) < 2:
                        gap = abs((g[0] + g[2]) / 2 - (gj[0] + gj[2]) / 2)
                    else:
                        continue
                    if 2.0 <= gap <= 9.0:
                        wall_like += 1
                        break
            if wall_like < len(ring) // 2:
                furniture.update(ring)
            break
    return furniture


def _interior_walls(pg, bbox, tol_pt=14.0):
    """室内隔墙线：直接从平面图提取墙线（长线），排除外墙、家具环与窗框线对，
    合并双线与门洞断口。

    返回 [('h'|'v', coord, start, end), ...] pt 坐标（coord 为墙线所在 y/x）。"""
    bx0, by0, bx1, by1 = bbox
    all_segs = []
    raw = []
    for it in pg.get_drawings():
        for sub in it['items']:
            if sub[0] != 'l':
                continue
            _, s, e = sub
            dx, dy = e.x - s.x, e.y - s.y
            L = math.hypot(dx, dy)
            if L < 25:
                continue
            ang = abs(math.degrees(math.atan2(dy, dx)))
            x1, y1, x2, y2 = min(s.x, e.x), min(s.y, e.y), max(s.x, e.x), max(s.y, e.y)
            if ang < 1 or ang > 179:
                yc = (s.y + e.y) / 2
                if by0 + tol_pt < yc < by1 - tol_pt:
                    all_segs.append((x1, y1, x2, y2))
                    raw.append(('h', yc, x1, x2))
            elif abs(ang - 90) < 1:
                xc = (s.x + e.x) / 2
                if bx0 + tol_pt < xc < bx1 - tol_pt:
                    all_segs.append((x1, y1, x2, y2))
                    raw.append(('v', xc, y1, y2))
    # 1) 家具闭合小环剔除（桌/床/柜等）
    furniture = _furniture_rings(all_segs)
    # 2) 窗框线对剔除：平行线间距 2~8pt、长度 ≤90pt(≈2.4m@1:100)
    drop = set()
    for i in range(len(all_segs)):
        for j in range(i + 1, len(all_segs)):
            if i in furniture or j in furniture or i in drop or j in drop:
                continue
            gi, gj = all_segs[i], all_segs[j]
            h_i = (abs(gi[1] - gi[3]) < 2 and abs(gj[1] - gj[3]) < 2)
            if not h_i:
                v_i = (abs(gi[0] - gi[2]) < 2 and abs(gj[0] - gj[2]) < 2)
                if not v_i:
                    continue
            if h_i:
                gap = abs((gi[1] + gi[3]) / 2 - (gj[1] + gj[3]) / 2)
                li, lj = gi[2] - gi[0], gj[2] - gj[0]
            else:
                gap = abs((gi[0] + gi[2]) / 2 - (gj[0] + gj[2]) / 2)
                li, lj = gi[3] - gi[1], gj[3] - gj[1]
            if not (2.0 <= gap <= 8.0):
                continue
            if li > 90 or lj > 90:
                continue
            # 窗框线必贴外墙（bbox 边 ±12pt）；室内的短双线是隔墙，不删
            if h_i:
                near_edge = min(abs((gi[1] + gi[3]) / 2 - by0), abs((gi[1] + gi[3]) / 2 - by1))
            else:
                near_edge = min(abs((gi[0] + gi[2]) / 2 - bx0), abs((gi[0] + gi[2]) / 2 - bx1))
            if near_edge > 12:
                continue
            drop.add(i)
            drop.add(j)
    # 3) 保留非家具非窗线的长线并合并（双线墙/门洞断口）
    lines = []
    for idx, (ori, c, a, b) in enumerate(raw):
        if idx in furniture or idx in drop:
            continue
        lines.append([ori, c, a, b, 1])
    out = []
    for m in sorted(lines, key=lambda m: (m[0], m[1])):
        ori, c, a, b, _ = m
        placed = False
        for g in out:
            if g[0] == ori and abs(g[1] - c) <= 6:
                if not (b < g[2] - 30 or a > g[3] + 30):
                    n = g[4] + 1
                    g[1] = (g[1] * g[4] + c) / n
                    g[2] = min(g[2], a)
                    g[3] = max(g[3], b)
                    g[4] = n
                    placed = True
                    break
        if not placed:
            out.append([ori, c, a, b, 1])
    return [(m[0], m[1], m[2], m[3]) for m in out if m[3] - m[2] >= 40]


def _find_stair_run(seq, key_along, key_range1, key_range2):
    """在按沿梯方向坐标排序的平行线中找最长的等距踏步串。"""
    seq = sorted(seq, key=lambda t: t[key_along])
    best = None
    n = len(seq)
    i = 0
    while i < n:
        j = i + 1
        gaps = []
        while j < n:
            gap = seq[j][key_along] - seq[j - 1][key_along]
            if gap < 2:
                j += 1
                continue
            len_close = abs((seq[j][key_range2] - seq[j][key_range1])
                            - (seq[j - 1][key_range2] - seq[j - 1][key_range1])) < 10
            avg = sum(gaps) / len(gaps) if gaps else gap
            if len_close and 4 <= gap <= 48 and abs(gap - avg) <= 6:
                gaps.append(gap)
                j += 1
            else:
                break
        cnt = j - i
        if cnt >= 4 and len(gaps) >= 2:
            avg_len = sum(t[key_range2] - t[key_range1] for t in seq[i:j]) / cnt
            if 12 <= avg_len <= 70 and (best is None or cnt > best['n']):
                r1 = min(t[key_range1] for t in seq[i:j])
                r2 = max(t[key_range2] for t in seq[i:j])
                best = {'orient': seq[i][0], 'n': cnt,
                        'cx': sum(t[key_along] for t in seq[i:j]) / cnt,
                        'cy': (r1 + r2) / 2, 'steps': cnt, 'width': avg_len,
                        'gap': sum(gaps) / max(len(gaps), 1)}
        i = max(j, i + 1)
    return best


def _stairs(pg, bbox):

    """楼梯识别：等距平行短线组（踏步），返回 {orient, cx, cy, steps, width} pt 坐标或 None。"""

    x0, y0, x1, y1 = bbox

    lines = []

    for it in pg.get_drawings():

        for sub in it['items']:

            if sub[0] != 'l':

                continue

            _, s, e = sub

            L = math.hypot(e.x - s.x, e.y - s.y)

            if not (18 <= L <= 60):

                continue

            ang = abs(math.degrees(math.atan2(e.y - s.y, e.x - s.x)))

            if ang < 1 or ang > 179:

                lines.append(('h', (s.y + e.y) / 2, min(s.x, e.x), max(s.x, e.x)))

            elif abs(ang - 90) < 1:

                lines.append(('v', (s.x + e.x) / 2, min(s.y, e.y), max(s.y, e.y)))



    def scan_group(seq, key_along, key_range1, key_range2):

        # seq 按沿梯方向坐标排序的平行线组；返回最长的等距组
        seq = sorted(seq, key=lambda t: t[key_along])
        merged = []
        for item in seq:
            if merged and abs(item[key_along] - merged[-1][key_along]) < 2:
                last = merged[-1]
                merged[-1] = (last[0], (last[1] + item[1]) / 2,
                              min(last[2], item[2]), max(last[3], item[3]))
            else:
                merged.append(item)
        seq = merged

        best = None

        i = 0

        while i < len(seq):

            j = i

            gaps = []

            while j + 1 < len(seq):

                gap = seq[j + 1][key_along] - seq[j][key_along]

                if 4 <= gap <= 48 and abs((seq[j + 1][key_range2] - seq[j + 1][key_range1]) - (seq[j][key_range2] - seq[j][key_range1])) < 10:

                    gaps.append(gap)

                    j += 1

                else:

                    break

            n = j - i + 1

            if n >= 4:

                cx = (seq[i][key_along] + seq[j][key_along]) / 2

                r1 = min(l[key_range1] for l in seq[i:j + 1])

                r2 = max(l[key_range2] for l in seq[i:j + 1])

                if best is None or n > best['n']:

                    best = {'orient': seq[0][0], 'n': n, 'cx': cx, 'cy': (r1 + r2) / 2,

                            'steps': n, 'width': r2 - r1, 'gap': sum(gaps) / max(len(gaps), 1)}

            i = j + 1

        return best



    def scan(seq, orient):

        # 先按轴线坐标聚类（竖线按 x、横线按 y），再在每组内沿梯方向找等距序列

        groups = {}

        for l in seq:

            key = round(l[1] / 50.0)

            groups.setdefault(key, []).append(l)

        best = None

        for g in groups.values():

            if len(g) < 4:

                continue

            g = sorted(g, key=lambda l: l[2])

            i = 0

            n = len(g)

            while i < n:

                j = i

                gaps = []

                while j + 1 < n:

                    gap = g[j + 1][2] - g[j][2]

                    len_close = abs((g[j + 1][3] - g[j + 1][2]) - (g[j][3] - g[j][2])) < 5

                    if len_close and 4 <= gap <= 48:

                        gaps.append(gap)

                        j += 1

                    else:

                        break

                cnt = j - i + 1

                if cnt >= 4 and len(gaps) >= 2:

                    avg_gap = sum(gaps) / len(gaps)

                    gap_ok = max(gaps) - min(gaps) < 6

                    if gap_ok and (best is None or cnt > best['n']):

                        r1 = min(l[2] for l in g[i:j + 1])

                        r2 = max(l[3] for l in g[i:j + 1])

                        avg_len = sum(l[3] - l[2] for l in g[i:j + 1]) / cnt

                        best = {'orient': orient, 'n': cnt, 'cx': sum(l[1] for l in g[i:j + 1]) / cnt,

                                'cy': (r1 + r2) / 2, 'steps': cnt, 'width': avg_len, 'gap': avg_gap}

                i = j + 1

        return best



    vlines = [l for l in lines if l[0] == 'v']

    hlines = [l for l in lines if l[0] == 'h']

    cand_v = _find_stair_run(vlines, 1, 2, 3)
    cand_h = _find_stair_run(hlines, 1, 2, 3)
    cand = max((c for c in (cand_v, cand_h) if c), key=lambda c: c['n'], default=None)

    if cand is None:

        return None

    if cand['orient'] == 'v':
        inside = x0 - 2 <= cand['cx'] <= x1 + 2 and y0 - 2 <= cand['cy'] <= y1 + 2
    else:
        inside = y0 - 2 <= cand['cx'] <= y1 + 2 and x0 - 2 <= cand['cy'] <= x1 + 2
    if not inside:
        return None

    return cand





def _openings(pg, bbox):

    """门窗提取。



    门：弧线(1/4圆)+门扇线(铰链->门扇端，长=门宽)。铰链在墙上(含隔墙)，

        门洞中心 = 铰链 + 门宽/2 沿墙；门框朝向 = 门扇方向。

    窗：4 条平行线簇(线长=窗宽)，中心在墙线上。

    返回 (doors, windows)：

      doors:   [(cx, cy, face, width_pt, swing_deg, swing_len)]

      windows: [(cx, cy, face, width_pt)]

    """

    x0, y0, x1, y1 = bbox

    short = []

    for it in pg.get_drawings():

        for sub in it['items']:

            if sub[0] != 'l':

                continue

            _, s, e = sub

            L = math.hypot(e.x - s.x, e.y - s.y)

            if 16 <= L <= 36:

                short.append((s.x, s.y, e.x, e.y, L))



    def near(pt, q, tol=3.0):

        return math.hypot(pt[0] - q[0], pt[1] - q[1]) <= tol



    def in_box(pt, pad=4.0):

        return x0 - pad <= pt[0] <= x1 + pad and y0 - pad <= pt[1] <= y1 + pad



    doors = []

    seen = set()

    for it in pg.get_drawings():

        for sub in it['items']:

            if sub[0] != 'c':

                continue

            _, s, _c1, _c2, e = sub

            dx, dy = e.x - s.x, e.y - s.y

            chord = math.hypot(dx, dy)

            if not (18 <= chord <= 52):

                continue

            mx, my = (s.x + e.x) / 2, (s.y + e.y) / 2

            o1 = (mx - dy / 2, my + dx / 2)

            o2 = (mx + dy / 2, my - dx / 2)

            for o in (o1, o2):

                key = (round(o[0]), round(o[1]))

                if key in seen:

                    continue

                for ax, ay, bx, by, L in short:

                    leaf = None

                    if near((ax, ay), o):

                        leaf = (bx, by)

                    elif near((bx, by), o):

                        leaf = (ax, ay)

                    if leaf is None:

                        continue

                    seen.add(key)

                    swing = (leaf[0] - o[0], leaf[1] - o[1])

                    sw_len = math.hypot(*swing)

                    if sw_len < 12:

                        continue

                    ux, uy = swing[0] / sw_len, swing[1] / sw_len

                    perp1 = (-uy, ux)

                    perp2 = (uy, -ux)

                    half = sw_len / 2

                    c1 = (o[0] + perp1[0] * half, o[1] + perp1[1] * half)

                    c2 = (o[0] + perp2[0] * half, o[1] + perp2[1] * half)

                    center = c1 if in_box(c1) or not in_box(c2) else c2

                    if not in_box(center):

                        center = (o[0], o[1])

                    face = _face_of(center[0], center[1], bbox)

                    swing_deg = math.degrees(math.atan2(uy, ux))

                    doors.append((center[0], center[1], face, chord / math.sqrt(2.0), swing_deg, sw_len))

                    break



    doors.sort(key=lambda d: (round(d[0]), round(d[1])))

    dedup = []

    for d in doors:

        if any(math.hypot(d[0] - q[0], d[1] - q[1]) < 14 for q in dedup):

            continue

        dedup.append(d)

    doors = dedup



    lines = []

    for it in pg.get_drawings():

        for sub in it['items']:

            if sub[0] != 'l':

                continue

            _, s, e = sub

            dx, dy = e.x - s.x, e.y - s.y

            L = math.hypot(dx, dy)

            if not (12 <= L <= 130):

                continue

            ang = abs(math.degrees(math.atan2(dy, dx)))

            if ang < 1 or ang > 179:

                lines.append(('h', (s.y + e.y) / 2, min(s.x, e.x), max(s.x, e.x)))

            elif abs(ang - 90) < 1:

                lines.append(('v', (s.x + e.x) / 2, min(s.y, e.y), max(s.y, e.y)))

    groups = []

    for ln in lines:

        placed = False

        for g in groups:

            if g[0] == ln[0] and abs(g[1] - ln[1]) <= 12 and not (ln[3] < g[2] - 2 or ln[2] > g[3] + 2):

                g[1] = (g[1] * g[4] + ln[1]) / (g[4] + 1)

                g[2] = min(g[2], ln[2])

                g[3] = max(g[3], ln[3])

                g[4] += 1

                placed = True

                break

        if not placed:

            groups.append([ln[0], ln[1], ln[2], ln[3], 1])

    windows = []

    for g in groups:

        if g[4] < 2:

            continue

        orient, c, a, b = g[0], g[1], g[2], g[3]

        cx, cy, w = (c, (a + b) / 2, b - a) if orient == 'v' else ((a + b) / 2, c, b - a)

        if not in_box((cx, cy), 2.0):

            continue

        if w < 10 or w > 130:

            continue

        face = _face_of(cx, cy, bbox)

        windows.append((cx, cy, face, w))

    windows.sort(key=lambda wd: (wd[2], wd[0]))

    dedup_w = []

    for wd in windows:

        if any(wd[2] == q[2] and abs(wd[0] - q[0]) < 12 for q in dedup_w):

            continue

        dedup_w.append(wd)

    return doors, dedup_w





def _face_of(cx, cy, bbox):
    x0, y0, x1, y1 = bbox
    dists = [(cy - y0, 'n'), (y1 - cy, 's'), (cx - x0, 'w'), (x1 - cx, 'e')]
    return min(dists)[1]


def _slab_bars(pg, min_len=60):
    """剖面页楼板线：长横条。返回 (x0, y, x1)。"""
    out = []
    for it in pg.get_drawings():
        r = it['rect']
        w, h = r.x1 - r.x0, r.y1 - r.y0
        if r.x0 > 940 or r.y0 > 700:
            continue
        if w >= min_len and 3 <= h <= 10 and (it.get('fill') is not None or (it.get('width') or 0) >= 0.8):
            out.append((float(r.x0), float(r.y0), float(r.x1)))
    return out


def _wall_blocks(pg):
    """墙体填充条（厚 5-9pt 的长条）按连通性分组，返回每组的 bbox。排除图签栏(x>960)与框外。"""
    rects = []
    for it in pg.get_drawings():
        r = it['rect']
        if it.get('fill') is None:
            continue
        w, h = r.x1 - r.x0, r.y1 - r.y0
        # 排除图签栏(x0>960)、图框外与整页背景
        if r.x0 > 960 or r.x1 < 40 or r.y0 < 30 or r.y1 > 830:
            continue
        if w >= 600 or h >= 500:
            continue
        # 长条状：长度 >= 6 倍厚度，厚度 3-9pt，长度 >= 36pt
        if (w >= 36 and 3 <= h <= 9 and w >= 6 * h) or (h >= 36 and 3 <= w <= 9 and h >= 6 * w):
            rects.append((float(r.x0), float(r.y0), float(r.x1), float(r.y1)))
    groups = []
    for x0, y0, x1, y1 in rects:
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        placed = False
        for g in groups:
            gx0, gy0, gx1, gy1 = g
            if gx0 - 12 <= cx <= gx1 + 12 and gy0 - 12 <= cy <= gy1 + 12:
                g[0], g[1] = min(gx0, x0), min(gy0, y0)
                g[2], g[3] = max(gx1, x1), max(gy1, y1)
                placed = True
                break
        if not placed:
            groups.append([x0, y0, x1, y1])
    return [tuple(g) for g in groups]


def _hlines(pg, min_len=80):
    rows = []
    for it in pg.get_drawings():
        for sub in it['items']:
            if sub[0] == 'l':
                _, s, e = sub
                if abs(s.y - e.y) < HLINE_TOL and abs(s.x - e.x) >= min_len:
                    rows.append((min(s.x, e.x), max(s.x, e.x), (s.y + e.y) / 2))
            elif sub[0] == 're':
                _, r, _w = sub
                if r.x1 - r.x0 >= min_len and r.y1 - r.y0 < 3:
                    rows.append((float(r.x0), float(r.x1), (r.y0 + r.y1) / 2))
    rows.sort(key=lambda t: t[2])
    return rows


def _slopes(pg, min_len=40):
    out = []
    for it in pg.get_drawings():
        for sub in it['items']:
            if sub[0] == 'l':
                _, s, e = sub
                dx, dy = e.x - s.x, e.y - s.y
                length = math.hypot(dx, dy)
                if length < min_len:
                    continue
                ang = abs(math.degrees(math.atan2(dy, dx)))
                if 8 < ang < 70 or 110 < ang < 172:
                    out.append((float(length), ang))
    return out


def _outline_pt(poly, tol=2.5):
    simple = poly.simplify(tol)
    pts = list(simple.exterior.coords)
    if pts and pts[0] == pts[-1]:
        pts = pts[:-1]
    return [[round(float(x), 2), round(float(y), 2)] for x, y in pts]


EMBED_MARK = 'farmhouse-scheme-v1'


def _embedded(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def _merge_segments(segs):
    """合并共线相邻线段，返回 [(ori, c, a, b), ...]。"""
    groups = {}
    for (x1, y1), (x2, y2) in segs:
        if abs(y1 - y2) < 0.02:
            key = ('h', round((y1 + y2) / 2, 3))
            groups.setdefault(key, []).append((min(x1, x2), max(x1, x2)))
        elif abs(x1 - x2) < 0.02:
            key = ('v', round((x1 + x2) / 2, 3))
            groups.setdefault(key, []).append((min(y1, y2), max(y1, y2)))
    out = []
    for (ori, c), spans in groups.items():
        spans.sort()
        start, end = spans[0]
        for a, b in spans[1:]:
            if a <= end + 0.05:
                end = max(end, b)
            else:
                out.append((ori, c, start, end))
                start, end = a, b
        out.append((ori, c, start, end))
    return out


def _merge_wall_segments(segs):
    """合并共线相邻的内墙线段（绝对米制），返回 [[x1,y1,x2,y2], ...]。"""
    groups = {}
    for (x1, y1), (x2, y2) in segs:
        if abs(y1 - y2) < 0.02:
            key = ('h', round((y1 + y2) / 2, 3))
            groups.setdefault(key, []).append((min(x1, x2), max(x1, x2)))
        elif abs(x1 - x2) < 0.02:
            key = ('v', round((x1 + x2) / 2, 3))
            groups.setdefault(key, []).append((min(y1, y2), max(y1, y2)))
        else:
            groups.setdefault(('f', len(groups)), []).append((0, 1))
    out = []
    for (ori, c), spans in groups.items():
        if ori == 'f':
            continue
        spans.sort()
        start, end = spans[0]
        for a, b in spans[1:]:
            if a <= end + 0.05:
                end = max(end, b)
            else:
                out.append([start, c, end, c] if ori == 'h' else [c, start, c, end])
                start, end = a, b
        out.append([start, c, end, c] if ori == 'h' else [c, start, c, end])
    return [[round(v, 3) for v in s] for s in out]


def _result_from_embedded(emb):
    """由出图时嵌入的方案数据精确重建 3D 解析结果（与几何解析同构）。"""
    from shapely.geometry import Point as _Point

    k = 28.35
    levels = []
    for entry in emb.get('levels') or []:
        outline = entry.get('outline') or []
        xs = [p[0] for p in outline]
        ys = [p[1] for p in outline]
        if not xs:
            continue
        minx, maxx = min(xs), max(xs)
        miny, maxy = min(ys), max(ys)
        spanx = max(maxx - minx, 1e-6)
        spany = max(maxy - miny, 1e-6)
        # 内墙：优先用模型墙表（房间共享边），老数据回退房间边线推断
        raw_segs = []
        for w in entry.get('walls') or []:
            x0, y0, x1, y1 = w[:4]
            if abs(x1 - x0) > abs(y1 - y0):
                raw_segs.append(((x0, (y0 + y1) / 2), (x1, (y0 + y1) / 2)))
            else:
                raw_segs.append((((x0 + x1) / 2, y0), ((x0 + x1) / 2, y1)))
        if not raw_segs and 'walls' not in entry:
            ox = Polygon(outline)
            inner = ox.buffer(-0.12)
            for r in entry.get('rooms') or []:
                x, y, w, d = r['x'], r['y'], r['w'], r['d']
                edges = [((x, y), (x + w, y)), ((x, y + d), (x + w, y + d)),
                         ((x, y), (x, y + d)), ((x + w, y), (x + w, y + d))]
                for a, b in edges:
                    mid = _Point((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                    if inner.contains(mid):
                        raw_segs.append((a, b))
        wall_segments = _merge_wall_segments(raw_segs)
        walls_rel = []
        for x1, y1, x2, y2 in wall_segments:
            walls_rel.append([round((x1 - minx) / spanx, 3), round((y1 - miny) / spany, 3),
                              round((x2 - minx) / spanx, 3), round((y2 - miny) / spany, 3)])
        doors, windows = [], []
        for frame_index, op in enumerate(entry.get('openings') or []):
            x0, y0, x1, y1 = op['at']
            mx = op.get('mx', (x0 + x1) / 2)
            my = op.get('my', (y0 + y1) / 2)
            rx = ((x0 + x1) / 2 - minx) / spanx
            rz = ((y0 + y1) / 2 - miny) / spany
            item = {'rx': round(rx, 3), 'rz': round(rz, 3),
                    'mx': round(float(mx), 3), 'my': round(float(my), 3),
                    'face': op.get('face') or 's',
                    'at': op['at'], 'hinge': op.get('hinge'), 'opens': op.get('opens'),
                    'w': round(max(abs(x1-x0),abs(y1-y0)), 4),
                    'sill': round(float(op.get('sill') or 0), 2),
                    'head': round(float(op.get('head') or 2.1), 2)}
            kind = 'Door' if op.get('type') == 'door' else 'Window'
            item.update(frame=kind+str(frame_index), label=('门' if kind=='Door' else '窗')+str(frame_index+1),
                        sill=float(op.get('sill') or 0),head=float(op.get('head') or 2.1))
            if op.get('type') == 'door':
                item['swing_deg'] = 0
                item['operation'] = op.get('operation') or 'swing'
                if op.get('glazed'):
                    item['glazed'] = True
                doors.append(item)
            else:
                windows.append(item)
        stairs = None
        s = entry.get('stairs')
        if s and s.get('flights'):
            fx0, fy0, fx1, fy1 = s['flights'][0]
            axis = s.get('axis') or 'x'
            width = (fx1 - fx0) if axis == 'y' else (fy1 - fy0)
            stairs = {
                'rx': round(((fx0 + fx1) / 2 - minx) / spanx, 3),
                'rz': round(((fy0 + fy1) / 2 - miny) / spany, 3),
                'mx': round((fx0 + fx1) / 2, 3),
                'my': round((fy0 + fy1) / 2, 3),
                'orient': 'h' if axis == 'x' else 'v',
                'steps': min(int(s.get('risers') or 0), 18),
                'risers': int(s.get('risers') or 0),
                'rise': round(float(s.get('rise') or 0), 4),
                'tread': round(float(s.get('tread') or 0), 4),
                'net_flight_width_m': round(float(s.get('net_flight_width') or 0), 3),
                'type': str(s.get('type') or ''),
                'width_m': round(max(0.6, min(2.6, width)), 2),
                'axis': axis,
                'flights': [[round(v, 3) for v in f] for f in s['flights']],
                'turn': [round(v, 3) for v in s.get('turn', s['flights'][0])],
            }
        footprint_pt = [[round(p[0] * k, 2), round(p[1] * k, 2)] for p in outline]
        rooms = []
        for rr in entry.get('rooms') or []:
            try:
                rooms.append({'name': rr.get('name') or '', 'use': rr.get('use') or '',
                              'x': round(float(rr.get('x', 0)), 3), 'y': round(float(rr.get('y', 0)), 3),
                              'w': round(float(rr.get('w', 0)), 3), 'd': round(float(rr.get('d', 0)), 3),
                              'circulation': bool(rr.get('circulation'))})
            except (TypeError, ValueError):
                continue
        levels.append({
            'page': None, 'plan_bounds_m':[minx,miny,maxx,maxy],
            'w_m': round(maxx - minx, 2),
            'd_m': round(maxy - miny, 2),
            'walls_rel': walls_rel,
            'wall_segments': wall_segments,
            'doors': doors,
            'windows': windows,
            'stairs': stairs,
            'footprint_pt': footprint_pt,
            'rooms': rooms,
        })
    main = levels[0] if levels else None
    buildings = []
    if main:
        pts = main['footprint_pt']
        bxs = [p[0] for p in pts]
        bys = [p[1] for p in pts]
        buildings.append({
            'outline_pt': pts,
            'bbox_pt': [round(min(bxs), 2), round(min(bys), 2), round(max(bxs), 2), round(max(bys), 2)],
            'w_m': round(float(emb.get('w_m') or main['w_m']), 2),
            'd_m': round(float(emb.get('d_m') or main['d_m']), 2),
        })
    site = None
    land = emb.get('land_outline')
    if land and len(land) >= 3:
        pts = [[round(p[0] * k, 2), round(p[1] * k, 2)] for p in land]
        sxs = [p[0] for p in pts]
        sys_ = [p[1] for p in pts]
        site = {
            'outline_pt': pts,
            'bbox_pt': [round(min(sxs), 2), round(min(sys_), 2), round(max(sxs), 2), round(max(sys_), 2)],
            'w_m': round((max(sxs) - min(sxs)) / k, 2),
            'd_m': round((max(sys_) - min(sys_)) / k, 2),
        }
    ridge = emb.get('ridge_m')
    eave = emb.get('eave_m')
    fh = (emb.get('floor_height_m') or [3.0])[0]
    from scheme_scene import build_scene
    model = build_scene(emb, levels) if land and levels else None
    return {
        'measured': model,
        'k_pt_per_m': round(k, 2),
        'location': str(emb.get('location') or ''),
        'style_key': emb.get('style_key') or 'xinjie',
        'courtyard_wall': (
            {
                'form': emb.get('courtyard_wall_form'),
                'height_m': emb.get('courtyard_wall_height_m'),
                'label': emb.get('courtyard_wall_label'),
                'warning': emb.get('courtyard_wall_warning'),
                'rule': emb.get('courtyard_wall_rule'),
                'source': 'pdf',
            }
            if emb.get('courtyard_wall_form') or emb.get('courtyard_wall_height_m') is not None
            else None
        ),
        'site': site,
        'buildings': buildings,
        'levels': levels,
        'floors': max(1, len(levels)),
        'floor_height_m': round(float(fh), 2),
        'height_m': ridge if ridge is not None else eave,
        'eave_m': eave,
        'ridge_m': ridge,
        'roof': emb.get('roof') or 'gable',
    }


class StaleSheetError(ValueError):
    """A bound drawing and its stored scheme no longer describe the same export."""


def _preview_regional(emb, key):
    """A transient alternative, always derived from a freshly verified original."""
    from regional_design import resolve, entry_design, PROFILES
    from scheme_roof import slope_roof, roof_policy
    from shapely.geometry import Polygon, box
    from shapely import union_all
    if key not in PROFILES:
        raise StaleSheetError('请选择列表中的风貌。')
    profile=resolve(dict(style=key))
    entries=emb['levels']
    top=Polygon(entries[-1]['outline'])
    cover=top.difference(union_all([box(*r) for r in emb.get('terraces',[])]))
    house=Polygon(entries[0]['outline'])
    limit=Polygon(emb['site_plan']['limit']).intersection(Polygon(emb['land_outline']))
    old=emb.get('roof_policy') or {}
    form=emb.get('roof_preference') or ('flat' if old.get('kind')=='flat' else 'pitched')
    cap=min(120, float(emb.get('roof_height_limit') or 120), float(old.get('limit_m') or 120))
    explicit=old.get('limit_m') if old.get('ridge_source')!='按全跨试排' else None
    p=dict(style=key,_regional=profile,facade_mode=emb.get('facade_mode'),roof_form=form,_roof_cap_m=cap)
    policy=roof_policy(cover,emb['eave_m'],explicit,emb.get('entrance_side'),p)
    if policy.get('issue'):
        raise StaleSheetError('试看受原方案限制。'+policy['issue'])
    ridge=policy['ridge_m']
    roof=slope_roof(cover,emb['eave_m'],ridge,policy.get('axis'),policy['kind']) if ridge else None
    porch=entry_design(profile,entries[0],house,limit) if p['facade_mode']=='layered' else None
    return dict(emb,style_key=key,regional=profile,entry_design=porch,roof_policy=policy,
                roof=policy['kind'] if roof else 'flat_terrace',ridge_m=ridge,roof_faces=roof['faces'] if roof else [])


def parse_pdf(data: bytes, preview_style=None) -> dict:
    doc = fitz.open(stream=data, filetype='pdf')
    try:
        _meta = doc.metadata or {}
        _keywords = str(_meta.get('keywords') or '')
        if EMBED_MARK in _keywords:
            emb = _embedded(_keywords.split(EMBED_MARK, 1)[1].strip())
            if emb is not None:
                bound = 'evidence' in emb or 'evidence_digest' in emb
                if bound:
                    from sheet_binding import bound_pages_current, page_stamp
                    if len(doc) > 80 or not bound_pages_current(emb, [page_stamp(p) for p in doc]):
                        raise StaleSheetError('图页与内嵌模型版本不一致，请从原方案重新导出完整图集后再建模。')
                original=emb.get('style_key')
                can_preview=bool(bound and emb.get('scene_version')==2 and emb.get('regional')
                                 and (emb.get('site_plan') or {}).get('limit') and emb.get('roof_policy'))
                if preview_style and preview_style!=original:
                    if not can_preview:
                        raise StaleSheetError('此图没有绑定风貌参数，请先使用新版方案出图。')
                    emb=_preview_regional(emb,preview_style)
                result = _result_from_embedded(emb)
                result.update(original_style=original, can_preview=can_preview,
                              style_preview=original!=emb.get('style_key'),
                              preview_note=(emb.get('roof_policy') or {}).get('note',''))
                result['page_binding'] = bound
                if bound and (result.get('measured') or {}).get('exact'):
                    from room_measure import measurements
                    result['room_schedule'] = measurements(emb)
                return result
        pages = []
        for i, pg in enumerate(doc):
            pages.append({'index': i, 'polys': _closed_polys(pg),
                          'bars': _wall_bars(pg), 'hlines': _hlines(pg),
                          'slopes': _slopes(pg), 'cell': _scale_cell(pg)})

        # ---- 1. 总平面页：首个含大地块轮廓（≥30000pt²）的页，最大轮廓=院落红线 ----
        site = None
        site_page_index = None
        building_polys = []
        for page in pages:
            big = [p for p in page['polys'] if p.area >= 6000]
            def _bbox_area(p):
                b = p.bounds
                return (b[2] - b[0]) * (b[3] - b[1])
            outer = max((p for p in big if _bbox_area(p) >= 30000), key=_bbox_area, default=None)
            if outer is None:
                continue
            inners = [p for p in big if p is not outer and p.area >= 2500]
            if not inners:
                continue
            site = outer
            site_page_index = page['index']
            building_polys = sorted(inners, key=lambda q: -q.area)[:3]
            break

        # 总平面页比例（pt/m）
        k_site = 28.35
        if site is not None and site_page_index is not None and building_polys:
            cell = pages[site_page_index]['cell']
            ref_w = building_polys[0].bounds[2] - building_polys[0].bounds[0]
            k_site = _pick_k(cell, ref_w, 5.0, 20.0, default=28.35)

        # 建筑轮廓 = 总平面建筑轮廓外扩半墙厚(0.24m≈6.8pt)
        buildings = []
        for p in building_polys:
            outline = p.buffer(6.8, join_style=2)
            x0, y0, x1, y1 = outline.bounds
            buildings.append({
                'outline_pt': _outline_pt(outline),
                'bbox_pt': [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)],
                'w_m': round((x1 - x0) / k_site, 2),
                'd_m': round((y1 - y0) / k_site, 2),
            })

        # ---- 2. 平面图页：墙条聚类定主楼 bbox、比例、隔墙、门窗 ----
        levels = []
        for page in pages:
            if page['index'] == site_page_index:
                continue
            if len(page['slopes']) >= 8:
                continue  # 立面/剖面页不是平面图（平面图楼梯斜线仅少量）
            bars_page = page['bars']
            bx0 = by0 = bx1 = by1 = None
            k_page = None
            outline_like = False
            if len(bars_page) < 8 and page['polys']:
                # 新版图纸墙为闭合环（填充条少）：最大闭合多边形即建筑外轮廓
                top = max(page['polys'], key=lambda q: q.area)
                if top.area >= 6000:
                    x0, y0, x1, y1 = top.bounds
                    kt = _pick_k_plan(page['cell'], x1 - x0, y1 - y0)
                    if kt:
                        bx0, by0, bx1, by1 = x0, y0, x1, y1
                        k_page = kt
                        outline_like = True
            if bx0 is None:
                clusters = _cluster_boxes(bars_page)
                if not clusters:
                    continue
                clusters.sort(key=lambda c: -((c[2] - c[0]) * (c[3] - c[1])))
                bx0, by0, bx1, by1 = clusters[0]
                k_page = _pick_k_plan(page['cell'], bx1 - bx0, by1 - by0)
                if not k_page:
                    continue
            w_m = (bx1 - bx0) / k_page
            d_m = (by1 - by0) / k_page
            if not (6.0 <= w_m <= 22 and 4.0 <= d_m <= 22):
                continue
            rooms = _rooms_in(doc[page['index']], (bx0, by0, bx1, by1), k_page)
            if len(rooms) < 3 and len(bars_page) < 8 and not outline_like:
                continue  # 不是平面图（无房间划分且墙条稀少）
            walls = _interior_walls(doc[page['index']], (bx0, by0, bx1, by1))
            walls_rel = []
            wall_segments = []
            for ori, c, a, b in walls:
                if ori == 'h':
                    ax, ay, bx, by = a, c, b, c
                else:
                    ax, ay, bx, by = c, a, c, b
                rx1 = min(1.0, max(0.0, (ax - bx0) / (bx1 - bx0)))
                rz1 = min(1.0, max(0.0, (ay - by0) / (by1 - by0)))
                rx2 = min(1.0, max(0.0, (bx - bx0) / (bx1 - bx0)))
                rz2 = min(1.0, max(0.0, (by - by0) / (by1 - by0)))
                if math.hypot(rx2 - rx1, rz2 - rz1) < 0.05:
                    continue
                walls_rel.append([round(rx1, 3), round(rz1, 3), round(rx2, 3), round(rz2, 3)])
                wall_segments.append([round(ax / k_page, 3), round(ay / k_page, 3),
                                      round(bx / k_page, 3), round(by / k_page, 3)])
            doors_pt, windows_pt = _openings(doc[page['index']], (bx0, by0, bx1, by1))
            doors_rel = []
            for cx, cy, face, wpt, swing_deg, swing_len in doors_pt:
                doors_rel.append({'rx': round(min(1.0, max(0.0, (cx - bx0) / (bx1 - bx0))), 3),
                                  'rz': round(min(1.0, max(0.0, (cy - by0) / (by1 - by0))), 3),
                                  'mx': round(cx / k_page, 3),
                                  'my': round(cy / k_page, 3),
                                  'face': face,
                                  'w': round(min(1.3, max(0.5, wpt / k_page)), 2),
                                  'swing_deg': round(swing_deg, 1)})
            windows_rel = []
            for cx, cy, face, wpt in windows_pt:
                windows_rel.append({'rx': round(min(1.0, max(0.0, (cx - bx0) / (bx1 - bx0))), 3),
                                    'rz': round(min(1.0, max(0.0, (cy - by0) / (by1 - by0))), 3),
                                    'mx': round(cx / k_page, 3),
                                    'my': round(cy / k_page, 3),
                                    'face': face,
                                    'w': round(wpt / k_page, 2)})
            stairs = _stairs(doc[page['index']], (bx0, by0, bx1, by1))
            stairs_rel = None
            if stairs:
                if stairs['orient'] == 'v':
                    sx, sy = stairs['cx'], stairs['cy']
                else:
                    sx, sy = stairs['cy'], stairs['cx']
                stairs_rel = {'rx': round(min(1.0, max(0.0, (sx - bx0) / (bx1 - bx0))), 3),
                              'rz': round(min(1.0, max(0.0, (sy - by0) / (by1 - by0))), 3),
                              'mx': round(sx / k_page, 3),
                              'my': round(sy / k_page, 3),
                              'orient': stairs['orient'],
                              'steps': min(stairs['steps'], 18),
                              'width_m': round(max(0.6, min(2.6, stairs['width'] / k_page)), 2)}
            levels.append({'page': page['index'], 'w_m': round(w_m, 2), 'd_m': round(d_m, 2),
                           'plan_bbox': [bx0, by0, bx1, by1],
                           'footprint_pt': [[bx0, by0], [bx1, by0], [bx1, by1], [bx0, by1]],
                           'walls_rel': walls_rel, 'wall_segments': wall_segments,
                           'doors': doors_rel, 'windows': windows_rel,
                           'stairs': stairs_rel})

        # ---- 3. 剖面页：楼板线 → 各层进深位置；屋顶峰→总高 ----
        # 用平面页的层宽反推总平页比例（总平页内轮廓不一定是建筑本体）
        if site is not None and site_page_index is not None and levels and levels[0].get('w_m'):
            _cell = pages[site_page_index]['cell']
            _k2 = _pick_k(_cell, levels[0]['w_m'] * 28.35, 4.0, 30.0, default=k_site)
            if _k2 and abs(_k2 - k_site) > 0.1:
                k_site = _k2
                for _b in buildings:
                    _x0, _y0, _x1, _y1 = _b['bbox_pt']
                    _b['w_m'] = round((_x1 - _x0) / k_site, 2)
                    _b['d_m'] = round((_y1 - _y0) / k_site, 2)
        height_m = None
        roof = None
        slabs = []
        sec_page = None
        for page in pages:
            if page['slopes']:
                roof = roof or 'gable'
        for page in pages:
            if page['index'] == site_page_index:
                continue  # 总平面页（屋顶投影斜线多）不是剖面
            if len(page['slopes']) < 2:
                continue
            sb = _slab_bars(doc[page['index']])
            if not sb:
                continue
            ks = _pick_k(page['cell'], max(s[2] - s[0] for s in sb), 5.0, 20.0, default=28.35)
            if not ks:
                continue
            ded = []
            for x0, y, x1 in sorted(sb, key=lambda t: -t[1]):
                if ded and abs(ded[-1][1] - y) < 8:
                    ded[-1] = (min(ded[-1][0], x0), ded[-1][1], max(ded[-1][2], x1))
                else:
                    ded.append((x0, y, x1))
            if len(ded) >= 3 and (ded[0][2] - ded[0][0]) / ks >= 6.0:
                sec_page = page
                slabs = ded
                break
        if roof is None:
            roof = 'gable'
        if slabs and sec_page is not None:
            k_sec = _pick_k(sec_page['cell'], slabs[0][2] - slabs[0][0], 5.0, 20.0, default=28.35)
            floor_y = slabs[0][1]
            top_y = None
            for it in doc[sec_page['index']].get_drawings():
                r = it['rect']
                if r.x0 > 940 or r.y0 > 400:
                    continue
                w, h = r.x1 - r.x0, r.y1 - r.y0
                if 150 < w < 700 and 30 < h < 300:
                    if top_y is None or r.y0 < top_y:
                        top_y = r.y0
            if top_y is not None:
                height_m = round((floor_y - top_y) / k_sec, 2)

        if sec_page is not None:
            levels = [lv for lv in levels if lv['page'] != sec_page['index']]

        # ---- 4. 各层轮廓（剖面楼板线对位：低层到高层；缺失层沿用上一层或全楼） ----
        if levels and slabs and buildings and not any('plan_bbox' in lv for lv in levels):
            bx0, by0, bx1, by1 = buildings[0]['bbox_pt']
            building_d = by1 - by0
            slabs_low_first = sorted(slabs, key=lambda t: t[1], reverse=True)  # y 大(低)在前
            ref = slabs_low_first[0] if slabs_low_first else None
            prev_depth = building_d
            prev_offset = 0.0
            for i, lv in enumerate(levels):
                if ref is not None and i < len(slabs_low_first):
                    sx0, _, sx1 = slabs_low_first[i]
                    ref_len = max(ref[2] - ref[0], 1.0)
                    ratio_len = (sx1 - sx0) / ref_len
                    depth = ratio_len * building_d
                    offset = (sx0 - ref[0]) / ref_len * building_d
                    if depth < 3.0 * 28.35:
                        depth = prev_depth
                        offset = prev_offset
                    prev_depth, prev_offset = depth, offset
                else:
                    depth, offset = prev_depth, prev_offset
                ytop = by0 + offset
                ybot = by0 + offset + depth
                ytop = max(by0 - 2.0, min(ytop, by1 - 2.0))
                ybot = max(by0 + 2.0, min(ybot, by1 + 2.0))
                lv['footprint_pt'] = [[round(bx0, 2), round(ytop, 2)], [round(bx1, 2), round(ytop, 2)],
                                      [round(bx1, 2), round(ybot, 2)], [round(bx0, 2), round(ybot, 2)]]
        # 几何解析：把各层平面坐标归一到总平坐标（同页面帧、同比例 k_site），
        # 主楼外轮廓取首层平面外轮廓并置于院落居中；总平页其余内轮廓（控制线等）不作建筑。
        geo_placed = False
        if levels and site is not None:
            scx = (site.bounds[0] + site.bounds[2]) / 2
            scy = (site.bounds[1] + site.bounds[3]) / 2
            for lv in levels:
                pb = lv.pop('plan_bbox', None)
                if not pb:
                    continue
                p_x0, p_y0, p_x1, p_y1 = pb
                w, d = lv['w_m'], lv['d_m']
                kp = (p_x1 - p_x0) / w if w else 28.35
                ox = (scx - w * k_site / 2) / k_site
                oy = (scy - d * k_site / 2) / k_site
                lv['footprint_pt'] = [[round(ox * k_site, 2), round(oy * k_site, 2)],
                                      [round((ox + w) * k_site, 2), round(oy * k_site, 2)],
                                      [round((ox + w) * k_site, 2), round((oy + d) * k_site, 2)],
                                      [round(ox * k_site, 2), round((oy + d) * k_site, 2)]]
                segs = []
                for x1, y1, x2, y2 in lv.get('wall_segments') or []:
                    segs.append([round(ox + x1 - p_x0 / kp, 3), round(oy + y1 - p_y0 / kp, 3),
                                 round(ox + x2 - p_x0 / kp, 3), round(oy + y2 - p_y0 / kp, 3)])
                lv['wall_segments'] = segs
                for key in ('doors', 'windows'):
                    for op in lv.get(key) or []:
                        op['mx'] = round(ox + op['mx'] - p_x0 / kp, 3)
                        op['my'] = round(oy + op['my'] - p_y0 / kp, 3)
                st = lv.get('stairs')
                if st:
                    st['mx'] = round(ox + st['mx'] - p_x0 / kp, 3)
                    st['my'] = round(oy + st['my'] - p_y0 / kp, 3)
            if levels and levels[0].get('w_m'):
                f0 = levels[0]['footprint_pt']
                fx0 = min(p[0] for p in f0)
                fx1 = max(p[0] for p in f0)
                fy0 = min(p[1] for p in f0)
                fy1 = max(p[1] for p in f0)
                buildings = [{'outline_pt': f0,
                              'bbox_pt': [round(fx0, 2), round(fy0, 2), round(fx1, 2), round(fy1, 2)],
                              'w_m': levels[0]['w_m'], 'd_m': levels[0]['d_m']}]
                # 主楼+附楼：总平页其余封闭轮廓里，带“附楼/辅房…”标注且不包围主楼的，
                # 作为附属小楼（annex）保留；主楼轮廓仍以平面图首层为准并置于院落居中，
                # 附楼按总平页上相对主楼的位置平移同一偏移量。
                if building_polys and len(building_polys) > 1:
                    main_poly = building_polys[0]
                    mb = main_poly.bounds
                    mc = ((mb[0] + mb[2]) / 2, (mb[1] + mb[3]) / 2)
                    shift = ((fx0 + fx1) / 2 - mc[0], (fy0 + fy1) / 2 - mc[1])
                    keywords = ('附楼', '辅楼', '附房', '辅房', '附属', '柴房', '农具', '杂物', '车库')
                    spage = doc[site_page_index] if site_page_index is not None else None
                    site_text = ''
                    if spage is not None:
                        try:
                            site_text = spage.get_text('text') or ''
                        except Exception:
                            site_text = ''
                    for poly in building_polys[1:]:
                        bx0, by0, bx1, by1 = poly.bounds
                        ow, oh = (bx1 - bx0) / k_site, (by1 - by0) / k_site
                        if min(ow, oh) < 1.5 or max(ow, oh) > 14 or not (2.5 <= ow * oh <= 90):
                            continue
                        # 建筑控制线/院内大轮廓会包住主楼，不算附楼
                        if bx0 <= mb[0] and by0 <= mb[1] and bx1 >= mb[2] and by1 >= mb[3]:
                            continue
                        near = ''
                        if spage is not None:
                            try:
                                near = spage.get_text('text', clip=fitz.Rect(bx0 - 24, by0 - 24, bx1 + 24, by1 + 24)) or ''
                            except Exception:
                                near = ''
                        labeled = any(k in near for k in keywords)
                        if not labeled:
                            # 无就近标注时，只有在总平页出现“附楼/辅楼”字样且该轮廓是唯一小轮廓时才采用
                            extras = building_polys[1:]
                            if len(extras) != 1 or not any(k in site_text for k in ('附楼', '辅楼', '附房', '辅房')):
                                continue
                        outline = poly.buffer(6.8, join_style=2)
                        ox0, oy0, ox1, oy1 = outline.bounds
                        pts = [[round(px + shift[0], 2), round(py + shift[1], 2)] for px, py in _outline_pt(outline)]
                        buildings.append({
                            'outline_pt': pts,
                            'bbox_pt': [round(ox0 + shift[0], 2), round(oy0 + shift[1], 2),
                                        round(ox1 + shift[0], 2), round(oy1 + shift[1], 2)],
                            'w_m': round((ox1 - ox0) / k_site, 2),
                            'd_m': round((oy1 - oy0) / k_site, 2),
                            'annex': True,
                            'floors': 1,
                        })
                geo_placed = True

        # ---- 5. 地点/风貌/层数/层高 ----
        meta = doc.metadata or {}
        title = str(meta.get('title') or '')
        location = ''
        for pattern in (re.compile(r'^([一-龥]{2,8})[\s·\-\d]'),
                        re.compile(r'([一-龥]{2,8})(?:村|街道|镇)'),
                        re.compile(r'([一-龥]{2,6})')):
            m = pattern.search(title)
            if m:
                location = m.group(1)
                break
        style_key = 'xinjie'
        for pattern, key in STYLE_BY_LOCATION:
            if pattern.search(title):
                style_key = key
                break

        # No inferred building without actual drawing geometry.
        if not levels and not buildings:
            raise ValueError('未检测到可用的建筑轮廓或楼层平面。请提供带内嵌模型的方案图集或含可识别墙线的矢量图纸。')
        floors = max(1, len(levels))
        result = {
            'k_pt_per_m': round(k_site, 2),
            'location': location,
            'style_key': style_key,
            'site': None,
            'buildings': buildings,
            'levels': levels,
            'floors': floors,
            'floor_height_m': 3.0,
            'height_m': height_m,
            'roof': roof,
        }
        if site is not None:
            x0, y0, x1, y1 = site.bounds
            result['site'] = {
                'outline_pt': _outline_pt(site),
                'bbox_pt': [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)],
                'w_m': round((x1 - x0) / k_site, 2),
                'd_m': round((y1 - y0) / k_site, 2),
            }
            from scheme_scene import preview_fence
            result['fence'] = preview_fence(result['site'],buildings,k_site)
        if height_m and floors >= 1:
            denom = floors + (1 if result['roof'] == 'gable' else 0)
            fh = height_m / denom
            if 2.5 <= fh <= 4.0:
                result['floor_height_m'] = round(fh, 2)
            else:
                result['floor_height_m'] = 3.0
        return result
    finally:
        doc.close()


def audit_pdf(data: bytes, model3d=None) -> dict:
    from model_audit import compare
    return compare(parse_pdf(data), model3d)
