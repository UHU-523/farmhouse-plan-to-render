from collections import defaultdict
from math import dist, hypot
import re
from statistics import median

import pymupdf
from shapely.geometry import LineString, Point
from shapely.ops import polygonize, unary_union


RED = 0xff0000
COLOR_NAMES = {RED: '红色', 0xff00ff: '品红', 0x00ff00: '绿色', 0x00ffff: '青色', 0: '黑色'}
DIMENSION = re.compile(r'(\d+(?:\.\d{1,4})?)\s*(毫米|厘米|米|mm|cm|m)?', re.I)
UNITS = {'mm': .001, '毫米': .001, 'cm': .01, '厘米': .01, 'm': 1, '米': 1}
ROAD = re.compile(r'[\u4e00-\u9fffA-Za-z0-9]{1,24}(?:街|路|巷|大道|公路)|道路|村道|巷道')
PAVEMENT = {'水泥', '混凝土', '沥青', '水泥路面'}
BUILDING = {'砖', '木', '砖混', '砖木', '框架', '现状建筑'}


def linework(page):
    groups = defaultdict(list)
    for path in page.get_drawings():
        rgb = path.get('color')
        if not rgb or len(rgb) != 3:
            continue
        color = round(rgb[0] * 255) * 65536 + round(rgb[1] * 255) * 256 + round(rgb[2] * 255)
        last = None
        first = None
        contiguous = True
        for kind, *args in path['items']:
            if kind == 'l':
                a, b = map(tuple, args)
                if dist(a, b) > .01:
                    groups[color].append((a, b))
                if first is None:
                    first = a
                elif last != a:
                    contiguous = False
                last = b
            elif kind in ('re', 'qu'):
                item = args[0]
                points = (item.tl, item.tr, item.br, item.bl) if kind == 're' else (item.ul, item.ur, item.lr, item.ll)
                corners = [tuple(p) for p in points]
                groups[color].extend(zip(corners, corners[1:] + corners[:1]))
                contiguous = False
            else:
                contiguous = False
        if contiguous and path.get('closePath') and first is not None and dist(first, last) > .01:
            groups[color].append((last, first))
    return groups


def page_spans(page):
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    for block in page.get_text('dict', flags=flags)['blocks']:
        for line in block.get('lines', []):
            for span in line['spans']:
                text = span['text'].strip()
                if text:
                    rect = pymupdf.Rect(span['bbox'])
                    yield text, span['color'], tuple((rect.tl + rect.br) / 2), line['dir'], span['size']


def nearby_lines(center, direction, lines, limit):
    dx, dy = direction
    for a, b in lines:
        vx, vy = b[0] - a[0], b[1] - a[1]
        length = hypot(vx, vy)
        if length < 10 or abs((dx * vx + dy * vy) / length) < .97:
            continue
        ux, uy = vx / length, vy / length
        tx, ty = center[0] - a[0], center[1] - a[1]
        fraction = (tx * ux + ty * uy) / length
        offset = -dy * tx + dx * ty
        if -.08 <= fraction <= 1.08 and abs(offset) <= limit:
            yield abs(offset) + abs(fraction - .5) * 7, offset, length, a, b


def road_edges(center, direction, groups):
    dx, dy = direction
    pairs = []
    for color in (0xff00ff, 0x00ffff, 0):
        strokes = sorted(nearby_lines(center, direction, groups.get(color, []), 72))[:12]
        left = [entry for entry in strokes if entry[1] < -8 and entry[2] > 30]
        right = [entry for entry in strokes if entry[1] > 8 and entry[2] > 30]
        if left and right:
            pairs.append((left[0][0] + right[0][0], (left[0], right[0])))
    if not pairs:
        return []
    _, pair = min(pairs, key=lambda item: item[0])
    strokes = [sorted(((pt[0] - center[0]) * dx + (pt[1] - center[1]) * dy, pt) for pt in row[-2:]) for row in pair]
    start = max(-90, *(row[0][0] for row in strokes))
    end = min(90, *(row[1][0] for row in strokes))
    if end - start < 25:
        return []
    clipped = []
    for (ta, a), (tb, b) in strokes:
        clipped.append([tuple(v0 + (v1 - v0) * (value - ta) / (tb - ta) for v0, v1 in zip(a, b)) for value in (start, end)])
    return clipped


def calibration_options(spans, lines, page_number):
    matches = []
    for index, (text, color, center, direction, size) in enumerate(spans):
        match = DIMENSION.fullmatch(text)
        if not match or len(matches) > 320:
            continue
        token, unit = match.groups()
        if not unit and '.' not in token:
            continue
        inferred_m = float(token) * (UNITS[unit.lower()] if unit else 1)
        if not .15 <= inferred_m <= 600:
            continue
        close = sorted(nearby_lines(center, direction, lines.get(color, ()), max(8, min(32, size * 1.35))))[:4]
        for cost, _, length, a, b in close:
            ratio = inferred_m / length
            if .002 <= ratio <= 1.5:
                matches.append((ratio, index, cost, text, inferred_m, length, a, b))
    groups = []
    for seed in matches:
        cluster = sorted((m for m in matches if abs(m[0] / seed[0] - 1) <= .012), key=lambda m: m[2])
        used = set()
        selected = []
        for match in cluster:
            segment = tuple(sorted(match[-2:]))
            if match[1] in used or segment in used:
                continue
            used.update((match[1], segment))
            selected.append(match)
        if len(selected) >= 2:
            groups.append(selected)
    if not groups:
        return []
    best = max(groups, key=lambda group: (len(group), -sum(m[2] for m in group)))
    ratio = median(m[0] for m in best)
    if any(len(group) >= len(best) and abs(median(m[0] for m in group) / ratio - 1) > .025 for group in groups):
        return []
    return [{'id': f'PDF-{page_number}-SCALE', 'page': page_number, 'metres_per_pt': ratio,
             'marks': [m[3] for m in best[:6]], 'count': len(best),
             'label': f'第 {page_number} 页｜{len(best)} 处尺寸线相互吻合（待确认单位）'}]


def extract_pdf_site(data, result):
    with pymupdf.open(stream=data, filetype='pdf') as pdf:
        for index in range(min(len(pdf), 4)):
            page = pdf[index]
            page_number = index + 1
            lines = linework(page)
            if sum(map(len, lines.values())) > 16000:
                result['warnings'].append(f'PDF 第 {page_number} 页矢量过密，未尝试拼接边界。')
                continue
            spans = list(page_spans(page))[:2200]
            rotation = page.rotation_matrix

            def chart_position(xy):
                xy = pymupdf.Point(*xy) * rotation
                return [round(xy.x, 4), round(-xy.y, 4)]

            top = max(page.rect.get_area() * .001, 100)
            candidates = []
            for color, segments in lines.items():
                if len(segments) < 3:
                    continue
                closed = polygonize(unary_union([LineString([a, b]) for a, b in segments]))
                for poly in closed:
                    if (top <= poly.area <= page.rect.get_area() * .65 and not poly.interiors
                            and len(poly.exterior.coords) <= 1001):
                        candidates.append((color, poly))
            candidates.sort(key=lambda pair: (pair[0] != RED, -pair[1].area))
            red_candidates = [p for color, p in candidates if color == RED]
            suggested = red_candidates[0] if red_candidates and (len(red_candidates) == 1 or red_candidates[0].area > 2.5 * red_candidates[1].area) else None
            for idx, (color, poly) in enumerate(candidates[:20], 1):
                if len(result['boundaries']) >= 30:
                    break
                boundary_id = f'PDF-{page_number}-{idx}'
                result['boundaries'].append({'id': boundary_id, 'page': page_number, 'role': 'unknown',
                    'layer': f'第 {page_number} 页 · {COLOR_NAMES.get(color, f"#{color:06x}")}轮廓 {idx}',
                    'color_hex': f'#{color:06x}', 'area_pt2': poly.area, 'perimeter_pt': poly.length,
                    'points': [chart_position(pt) for pt in list(poly.exterior.coords)[:-1]]})
                if poly is suggested and 'suggested_boundary_id' not in result:
                    result['suggested_boundary_id'] = boundary_id
            if candidates:
                result['scale_options'].extend(calibration_options(spans, lines, page_number))

            declared = []
            surfaces = []
            context = []
            for text, _, center, direction, _ in spans:
                road = ROAD.search(text)
                if road:
                    declared.append((road.group(), center, direction))
                elif text in PAVEMENT:
                    surfaces.append((text, center, direction))
                if text in BUILDING:
                    containing = [poly for _, poly in candidates if poly is not suggested and poly.covers(Point(center))
                                  and (suggested is None or poly.intersection(suggested).area < poly.area * .05)]
                    building = min(containing, key=lambda poly: poly.area, default=None)
                    if suggested is None or not suggested.covers(Point(center)):
                        context.append({'kind': 'building', 'label': f'邻房候选 · {text}', 'page': page_number,
                                        'point': chart_position(center), 'points': [chart_position(pt) for pt in list(building.exterior.coords)[:-1]] if building else []})
            for text, center, direction in declared:
                edges = [[chart_position(pt) for pt in edge] for edge in road_edges(center, direction, lines)]
                context.append({'kind': 'road', 'label': text, 'page': page_number, 'point': chart_position(center), 'points': [], 'edges': edges})
            for text, center, direction in surfaces:
                if all(dist(center, known) > 70 for _, known, _ in declared):
                    edges = [[chart_position(pt) for pt in edge] for edge in road_edges(center, direction, lines)]
                    context.append({'kind': 'road_surface', 'label': f'{text} · 路面候选', 'page': page_number,
                                    'point': chart_position(center), 'points': [], 'edges': edges})
            page_text = page.get_text()
            area_note = re.search(r'建筑面积\s*(?:小于|不超过|≤|<|上限)\s*(\d+(?:\.\d+)?)\s*(?:平米|平方米|㎡|m²|m2)', page_text)
            if area_note:
                result['evidence'].append(f'第 {page_number} 页图注｜{area_note[0]}，计容口径与批准条件待核。')
            elif re.search(r'建筑面积\s*(?:小于|不超过|≤|<|上限)', page_text):
                result['evidence'].append(f'第 {page_number} 页检测到建筑面积条件。数值未在文字层读全，请查看原图。')
            result['site_context'].extend(context[:36])
        if result['boundaries']:
            result['unit'] = 'PDF 图纸坐标，实地单位待校准'
            result['warnings'].append('轮廓按矢量线提取，红线类型须按正式图纸确认。比例采用已核实的尺寸标注，不直接使用页脚比例。')
        if len(pdf) > 4:
            result['warnings'].append('矢量轮廓和周边要素仅检查前 4 页。')
