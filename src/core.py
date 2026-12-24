from __future__ import annotations

from io import BytesIO
import json
import math
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from unicodedata import normalize

import ezdxf
from pypdf import PdfReader
from shapely.affinity import scale, translate
from shapely.geometry import Polygon, box

from site_pdf import extract_pdf_site
from admin_divisions import address_context
from site_catalog import project_location, regional_materials
from courtyard_wall import normalize as normalize_courtyard_wall, rule_row as courtyard_wall_rule_row

ROOT = Path(__file__).resolve().parent.parent / 'data'
RULES = json.loads((ROOT / '03_规则库' / '新街街道_v1.json').read_text(encoding='utf-8-sig'))
DXF_UNITS = {1: (0.0254, '英寸'), 2: (0.3048, '英尺'), 4: (0.001, '毫米'),
             5: (0.01, '厘米'), 6: (1, '米')}
DEMO_LAND = [[0, 0], [14, 0], [14, 18], [0, 18]]
DEMO_BUILDING = [[1.5, 3], [12.5, 3], [12.5, 16.5], [1.5, 16.5]]
DOC = RULES['document']
SOURCE = RULES['source']


def number(value, *, low=0, high=10000):
    if value is None or value == '' or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) and low <= out <= high else None


def polygon(points):
    if not isinstance(points, list) or not 3 <= len(points) <= 1001:
        return None
    normalized = []
    for pt in points:
        if not isinstance(pt, list) or len(pt) != 2:
            return None
        xy = [number(v, low=-1e8, high=1e8) for v in pt]
        if None in xy:
            return None
        normalized.append(xy)
    candidate = Polygon(normalized)
    return candidate if candidate.is_valid and 0.001 < candidate.area < 1e7 and not candidate.is_empty else None


def outline(geom):
    return [[round(x, 4), round(y, 4)] for x, y in geom.exterior.coords[:-1]] if geom is not None else []


def role_for(layer):
    token = layer.casefold().strip()
    if any(s in token for s in ('建筑红线', '建筑控制', '可建范围', 'building_redline', 'building_boundary')):
        return 'building'
    if any(s in token for s in ('用地红线', '用地界', '宅基地红线', '宅基地界', 'land_redline', 'land_boundary')):
        return 'land'
    if '红线' in token:
        return 'land'
    if any(s in token for s in ('用地', '地块', '界址', '地界', 'land', 'site', 'parcel', 'plot')):
        return 'land'
    return 'unknown'


def extract_dxf(data, result):
    with TemporaryDirectory(prefix='farmhouse-dxf-') as directory:
        path = Path(directory) / 'drawing.dxf'
        path.write_bytes(data)
        drawing = ezdxf.readfile(path)
    units = DXF_UNITS.get(drawing.units)
    if units is None:
        result['warnings'].append('图纸未声明可识别的 $INSUNITS。请查底图单位或已知标距。')
        return
    scale, label = units
    result['unit'] = f'源 {label}，已换算为米'
    result['evidence'].append(f'DXF $INSUNITS={drawing.units}')
    result['evidence'].append('模型空间 XY 坐标，真北及测绘坐标系待核。')
    skipped = 0
    heuristic_logged = False
    for entity in drawing.modelspace():
        kind = entity.dxftype()
        layer = str(entity.dxf.layer)[:120]
        token = layer.casefold()
        if any(name in token for name in ('道路', '路缘', 'road', 'street')) and len(result['site_context']) < 30:
            if kind == 'LINE':
                path_points = [entity.dxf.start, entity.dxf.end]
            elif kind == 'LWPOLYLINE' and entity.dxf.extrusion.isclose((0, 0, 1)):
                vertices = list(entity.get_points('xyb'))
                path_points = [pt[:2] for pt in vertices] if len(vertices) <= 500 and all(abs(pt[2]) < 1e-9 for pt in vertices) else []
                if entity.closed and path_points:
                    path_points.append(path_points[0])
            else:
                path_points = []
            if len(path_points) >= 2:
                pts = [[point[0] * scale, point[1] * scale] for point in path_points]
                result['site_context'].append({'kind': 'road', 'label': f'道路候选 · {layer}', 'points': pts, 'point': pts[len(pts) // 2]})
        if kind == 'DIMENSION' and len(result['evidence']) < 20:
            try:
                measured = entity.get_measurement()
                dimtype = entity.dxf.get('dimtype', 0) & 7
                if dimtype in (0, 1) and isinstance(measured, (int, float)) and math.isfinite(measured):
                    text_override = entity.dxf.get('text', '')
                    hint = '｜存在手填标注，请对照原图' if text_override.strip() not in ('', '<>') else ''
                    result['evidence'].append(f'DXF 标注 {entity.dxf.handle}｜{layer}｜{measured * scale:.3f} m{hint}')
            except (AttributeError, TypeError, ValueError):
                pass
            continue
        if kind == 'LWPOLYLINE' and entity.closed:
            rows = list(entity.get_points('xyb'))
            if any(abs(row[2]) > 1e-9 for row in rows) or not entity.dxf.extrusion.isclose((0, 0, 1)):
                skipped += 1
                continue
            points = [[float(x) * scale, float(y) * scale] for x, y, _ in rows]
        elif kind == 'POLYLINE' and entity.is_closed and entity.is_2d_polyline:
            if any(abs(v.dxf.get('bulge', 0)) > 1e-9 for v in entity.vertices) or not entity.dxf.extrusion.isclose((0, 0, 1)):
                skipped += 1
                continue
            points = [[v.dxf.location.x * scale, v.dxf.location.y * scale] for v in entity.vertices]
        else:
            continue
        poly = polygon(points)
        if poly is None:
            skipped += 1
            continue
        color = entity.dxf.get('color', 256)
        line_type = entity.dxf.get('linetype', 'BYLAYER')
        layer_attributes = drawing.layers.get(layer).dxf if drawing.layers.has_entry(layer) else None
        if layer_attributes is not None:
            color = abs(layer_attributes.color) if color == 256 else color
            line_type = layer_attributes.linetype if line_type == 'BYLAYER' else line_type
        role = role_for(layer)
        # 红线启发：红色（color 1）或点划线型（红线常用）的闭合线 → 用地红线候选
        if role == 'unknown' and (color == 1 or line_type.upper() in ('DASHDOT', 'DASHDOT2', 'DASHDOTX2', 'CENTER', 'CENTER2', 'CENTERX2')):
            role = 'land'
            if not heuristic_logged:
                result['evidence'].append('按颜色/线型启发：红色或点划线的闭合线判为用地红线候选，请在界面确认。')
                heuristic_logged = True
        result['boundaries'].append({'id': str(entity.dxf.handle), 'layer': layer, 'color': color,
                                     'linetype': line_type, 'role': role, 'points': outline(poly),
                                     'area_m2': poly.area, 'perimeter_m': poly.length})
        if len(result['site_context']) < 30 and any(name in token for name in ('现状建筑', '邻房', 'existing_building')):
            center = poly.representative_point()
            result['site_context'].append({'kind': 'building', 'label': f'邻房候选 · {layer}',
                                           'point': [center.x, center.y], 'points': outline(poly)})
        if len(result['boundaries']) >= 30:
            result['warnings'].append('最多列出 30 条闭合线。请按图层导出有关红线后再核查。')
            break
    if skipped:
        result['warnings'].append(f'有 {skipped} 条曲线、非平面线或拓扑异常候选需在 CAD 中核查。')
    lands = [row for row in result['boundaries'] if row['role'] == 'land']
    if len(lands) == 1:
        min_x, min_y, max_x, max_y = polygon(lands[0]['points']).bounds
        result['width_m'], result['depth_m'] = round(max_x - min_x, 4), round(max_y - min_y, 4)
        result['evidence'].append('用地候选外接框，设计师应核对图层、法定面积口径与真北。')
    else:
        result['warnings'].append('用地线缺失或存在多个候选。请根据批准图纸选择红线。')
    if sum(row['role'] == 'building' for row in result['boundaries']) != 1:
        result['warnings'].append('建筑控制线缺失或存在多个候选。请按批准图纸判断类别，可参考图层、颜色和线型。')


DIMENSION_LABELS = {
    'width_m': r'(?:地块宽(?:度)?|用地宽(?:度)?|\b(?:site\s+)?width\b)',
    'depth_m': r'(?:地块进深|用地进深|\b(?:site\s+)?depth\b)',
}
UNIT_VALUES = {'mm': 0.001, '毫米': 0.001, 'cm': 0.01, '厘米': 0.01, 'm': 1, '米': 1}


def extract_pdf(data, result):
    reader = PdfReader(BytesIO(data), strict=False)
    if reader.is_encrypted:
        result['warnings'].append('PDF 已加密。请导入能本地访问的副本或手工录入。')
        return
    found = {key: set() for key in DIMENSION_LABELS}
    for idx, page in enumerate(reader.pages[:12], 1):
        page_text = normalize('NFKC', page.extract_text() or '')
        for key, label in DIMENSION_LABELS.items():
            for match in re.finditer(label + r'\s*[:：=]?\s*(\d+(?:\.\d+)?)\s*(毫米|厘米|米|mm\b|cm\b|m\b)', page_text, re.I):
                value, unit = match.groups()
                metres = number(float(value) * UNIT_VALUES[unit.lower()], low=0.01)
                if metres is not None:
                    found[key].add(metres)
                    result['evidence'].append(f'PDF 第{idx}页标注｜{match[0][:90]}')
    for key, values in found.items():
        if len(values) == 1:
            result[key] = next(iter(values))
        elif len(values) > 1:
            result['warnings'].append(f'{"地块宽度" if key == "width_m" else "地块进深"}标注存在冲突。请人工核验。')
    result['unit'] = '候选统一为米'
    extract_pdf_site(data, result)
    if not result['boundaries']:
        result['warnings'].append('本次未找到可用的 PDF 矢量闭合线。可录入测绘界址点或另导 DXF。')


def extract(filename, data):
    name = str(filename).replace('\\', '/').split('/')[-1][:150]
    kind = Path(name).suffix.lower().lstrip('.')
    result = {'name': name, 'type': kind, 'demo': False, 'width_m': None, 'depth_m': None, 'unit': '',
              'warnings': [], 'boundaries': [], 'evidence': [], 'scale_options': [], 'site_context': []}
    if kind == 'dxf':
        extract_dxf(data, result)
    elif kind == 'pdf':
        extract_pdf(data, result)
    elif kind in ('png', 'jpg', 'jpeg', 'webp'):
        result['warnings'].append('图像尺寸和边界需按原图标注核对。可手工录入或在导入时启用模型识别。')
    elif kind in ('geojson', 'json', 'kml', 'kmz', 'zip', 'csv', 'txt', 'shp'):
        try:
            from site_import import parse_import
            boundaries, evidence, warnings = parse_import(name, data)
        except ImportError:
            raise ValueError('导入模块不可用，请重新安装项目包。') from None
        result['type'] = 'import'
        result['unit'] = '源坐标已换算/平移到米'
        result['boundaries'].extend(boundaries)
        result['evidence'].extend(evidence)
        result['warnings'].extend(warnings)
        lands = [row for row in result['boundaries'] if row['role'] == 'land']
        if lands:
            poly = polygon(lands[0]['points'])
            min_x, min_y, max_x, max_y = poly.bounds
            result['width_m'], result['depth_m'] = round(max_x - min_x, 4), round(max_y - min_y, 4)
    else:
        raise ValueError('请选择 DXF、PDF、GeoJSON、KML/KMZ、SHP(zip)、CSV/TXT 界址点或图片文件。')
    return result


def sample():
    drawing = {'name': '合成地块｜14 × 18 m', 'type': 'sample', 'demo': True, 'width_m': 14, 'depth_m': 18,
               'unit': '米', 'warnings': [], 'evidence': ['合成样例｜坐标与标注均为演示'],
               'boundaries': [{'id': 'DEMO-L', 'layer': '用地红线', 'role': 'land', 'points': DEMO_LAND},
                              {'id': 'DEMO-B', 'layer': '建筑控制线', 'role': 'building', 'points': DEMO_BUILDING}]}
    project = dict(zip(('province', 'city', 'district', 'town'), RULES['region']))
    project.update(house_type='row', outside_ring='yes', stilt='no', elderly=True, accessible=True,
                   construction_type='new', min_storey_height_m=3.0,
                   courtyard=True, parking=True, basement=False, style='浙派民居', floors=3,
                   entrance='south', household_count=4, eligible_count=3, notes='合成演示：一层安排老人房',
                   parcel_mode='boundary', land_id='DEMO-L', building_id='DEMO-B', confirmed=True, setback_included='yes',
                   setback_m=None, land_width_m=14, land_depth_m=18, footprint_mode='regular', footprint_width_m=8,
                   footprint_depth_m=9, eave_m=9.6, ridge_m=12.4, dx_m=0, dy_m=0, window_policy='south_tall')
    return {'drawing': drawing, 'project': project}


def demo_solar(eave, building):
    if eave is None or building is None:
        return None
    # The synthetic site uses latitude 30.2°N at winter-solstice true solar noon and a level horizon.
    altitude = 90 - 30.2 - 23.44
    return {'label': '合成点位｜冬至真太阳正午｜平地影长示意',
            'azimuth_deg': 180, 'altitude_deg': round(altitude, 2),
            'shadow_m': round(eave / math.tan(math.radians(altitude)), 2)}


def conceptual_zones(building, project):
    if building is None:
        return []
    x0, y0, x1, y1 = building.bounds
    w, h = x1 - x0, y1 - y0
    x, y = x0 + w * 0.55, y0 + h * 0.54
    lower = '老人房/灵活房' if project.get('elderly') else '起居空间'
    if project.get('accessible'):
        lower += '（可达路径待核）'
    layouts = [(lower, box(x0, y0, x, y)), ('门厅与家务', box(x, y0, x1, y)),
               ('餐厨与生产储藏', box(x0, y, x, y1)), ('楼梯与卫浴', box(x, y, x1, y1))]
    if project.get('entrance') == 'north':
        layouts = [(label, translate(geom, yoff=y1 + y0 - geom.bounds[1] - geom.bounds[3])) for label, geom in layouts]
    elif project.get('entrance') == 'west':
        layouts = [(label, translate(geom, xoff=x1 + x0 - geom.bounds[0] - geom.bounds[2])) for label, geom in layouts]
    return [{'label': label, 'points': outline(geom)} for label, geom in layouts]


def coordinate_polygon(value):
    if not isinstance(value, str) or len(value) > 30000:
        return None
    points = [re.split(r'[\s,，;；]+', line.strip()) for line in value.strip().splitlines() if line.strip()]
    return polygon(points)


def pdf_calibration(drawing, project, land_line):
    choice = project.get('pdf_scale_id')
    page = land_line.get('page')
    if choice == 'edge':
        points = land_line.get('points')
        shape = polygon(points)
        edge = number(project.get('pdf_edge'), high=1000)
        metres = number(project.get('pdf_edge_length_m'), low=.05, high=2000)
        if shape is None or edge is None or not edge.is_integer() or metres is None or edge >= len(points):
            return None, ''
        index = int(edge)
        a, b = points[index], points[(index + 1) % len(points)]
        length = math.dist([float(x) for x in a], [float(x) for x in b])
        return (metres / length, f'实测标距 P{index + 1}–P{(index + 1) % len(points) + 1} 为 {metres:g} m。') if length > .001 else (None, '')
    options = drawing.get('scale_options')
    for option in options[:12] if isinstance(options, list) else []:
        if isinstance(option, dict) and option.get('page') == page and option.get('id') == choice:
            ratio = number(option.get('metres_per_pt'), low=.002, high=1.5)
            marks = option.get('marks', [])
            marks = '、'.join(str(mark)[:30] for mark in marks[:6]) if isinstance(marks, list) else ''
            return ratio, f'第 {page} 页尺寸线交叉核对：{marks}。'
    return None, ''


def fits_house_layout(width, depth):
    return min(width, depth) >= 4.5 and max(width, depth) >= 6.0


def fit_preview(limit, width, depth, dx, dy, maximum_area):
    x0, y0, x1, y1 = limit.bounds
    span_x, span_y = x1 - x0, y1 - y0
    target_width = min(span_x * .75, 150)
    target_depth = min(span_y * .75, 150)
    centers = [limit.representative_point().coords[0], limit.centroid.coords[0]]
    fractions = (.2, .35, .5, .65, .8)
    centers.extend((x0 + span_x * x, y0 + span_y * y) for x in fractions for y in fractions)
    best = None
    aspects = [(target_width, target_depth)]
    if width is None and depth is None:
        if math.isfinite(maximum_area) and maximum_area > 1:
            # Also try balanced program-sized options when the land aspect would make
            # a very long plate; keep the land-aligned aspect as the first candidate.
            side = math.sqrt(maximum_area)
            aspects.append((min(150, side), min(150, side)))
            aspects.append((min(150, side * 1.16), min(150, side / 1.16)))
            aspects.append((min(150, side / 1.16), min(150, side * 1.16)))
        aspects.extend([(min(target_width, target_depth * .8), min(target_depth, target_width * 1.5)),
                        (min(target_width, target_depth * 1.5), min(target_depth, target_width * .8)),
                        # 保证最小可布户型的长宽比（小/方形地块不再卡在正方形核心）
                        (4.5, 6.0), (6.0, 4.5), (5.0, 6.5), (6.5, 5.0)])
    for target_w, target_d in aspects:
        for x, y in centers:
            cx, cy = x + dx, y + dy
            lo, hi = 0., 1.
            for _ in range(14):
                proportion = (lo + hi) / 2
                w = width if width is not None else target_w * proportion
                h = depth if depth is not None else target_d * proportion
                candidate = box(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
                if w * h <= maximum_area and limit.covers(candidate):
                    lo = proportion
                    rank = (fits_house_layout(w, h), candidate.area)
                    if min(w, h) >= .1 and (best is None or rank > (fits_house_layout(best[1], best[2]), best[0].area)):
                        best = (candidate, w, h)
                else:
                    hi = proportion
        if best is not None and fits_house_layout(best[1], best[2]):
            break
    return best


def fit_along_site_edge(limit, rectangle, width, depth, maximum_area):
    """Extend one side of the rectangular core into the checked polygon."""
    if rectangle is None or not limit.covers(rectangle):
        return None

    # Leave a numerical margin for the millimetre-scale coordinates shared by preview and DXF.
    inside = limit.buffer(-.001, join_style='mitre')
    core = rectangle.buffer(-.002, join_style='mitre')
    published_limit = polygon(outline(limit))
    if inside.is_empty or core.is_empty or published_limit is None:
        return None
    bounds = rectangle.bounds
    lx0, ly0, lx1, ly1 = inside.bounds
    x0, y0, x1, y1 = bounds
    spare_x = max(0, (width if width is not None else 150) - (x1 - x0))
    spare_y = max(0, (depth if depth is not None else 150) - (y1 - y0))
    directions = ((0, -1, min(spare_x, x0 - lx0)), (1, -1, min(spare_y, y0 - ly0)),
                  (2, 1, min(spare_x, lx1 - x1)), (3, 1, min(spare_y, ly1 - y1)))

    def clip(index, shift):
        window = list(bounds)
        window[index] += shift
        clipped = inside.intersection(box(*window))
        pieces = [clipped] if clipped.geom_type == 'Polygon' else getattr(clipped, 'geoms', ())
        piece = next((part for part in pieces if part.geom_type == 'Polygon' and not part.interiors and part.covers(core)), None)
        if piece is None:
            return None
        rounded = polygon(outline(piece))
        return rounded if rounded is not None and limit.covers(rounded) and published_limit.covers(rounded) else None

    # Search each side separately so the fit preserves a simple main volume.
    best = None
    for index, sign, max_shift in directions:
        if max_shift <= .002:
            continue
        low, high = 0., max_shift
        candidate = clip(index, sign * high)
        if candidate is None or candidate.area > maximum_area:
            candidate = None
            for _ in range(14):
                shift = (low + high) / 2
                trial = clip(index, sign * shift)
                if trial is None or trial.area > maximum_area:
                    high = shift
                else:
                    low, candidate = shift, trial
        if candidate is None:
            continue
        if candidate.equals(box(*candidate.bounds)):
            continue
        if rectangle.area + .01 < candidate.area <= maximum_area and (best is None or candidate.area > best.area):
            best = candidate
    return best


def resolve_heights(project, constraints=None):
    """Fit missing elevations within the same limits used by the site check."""
    floor_cap, eave_cap, ridge_cap = (constraints[key] for key in ('floors', 'eave', 'ridge')) if constraints else (20, 100, 120)
    preferred_rise, drawing_rise = .6, .02
    specs = {'floors': (1, 20, '期望层数'), 'eave_m': (.1, 100, '后檐高度'),
             'ridge_m': (.1, 120, '坡屋顶总高度'), 'min_storey_height_m': (.1, 15, '最低设计层高')}
    values = {}
    for field, (low, high, label) in specs.items():
        raw = None if field=='ridge_m' and project.get('roof_form')=='flat' else project.get(field)
        value = number(raw, low=low, high=high)
        if raw not in (None, '') and (value is None or field == 'floors' and not value.is_integer()):
            unit = ' 层（整数）' if field == 'floors' else ' m'
            return None, {'field': field, 'message': f'「{label}」请输入 {low:g}–{high:g}{unit}。', 'options': []}
        values[field] = value

    floor_input, eave_input, ridge_input, minimum_input = values.values()
    baseline = 3. if project.get('construction_type') == 'new' else 2.5
    minimum = max(minimum_input or 0, baseline)

    def attempt(floors, eave, ridge):
        if (floors is not None and floors > floor_cap or eave is not None and eave > eave_cap + 1e-8
                or ridge is not None and ridge > ridge_cap + 1e-8):
            return None
        counts = [int(floors)] if floors is not None else range(min(3, int(floor_cap)), 0, -1)
        for count in counts:
            minimum_eave = count * minimum
            if eave is not None:
                if eave + 1e-8 >= minimum_eave and eave <= (ridge if ridge is not None else ridge_cap) + 1e-8:
                    return count, eave
                continue
            ceiling = min(eave_cap, ridge_cap if ridge is None else ridge - drawing_rise)
            if ceiling + 1e-8 >= minimum_eave:
                target = count * max(3.2, minimum)
                if ridge is not None:
                    target = min(target, max(minimum_eave, ridge - preferred_rise))
                return count, max(minimum_eave, min(target, ceiling))
        return None

    if minimum_input is not None and project.get('construction_type') == 'new' and minimum_input < baseline - 1e-8:
        return None, {'field': 'min_storey_height_m', 'message': f'最低设计层高低于 {baseline:.2f} m 方案基准。', 'options': []}

    fitted = attempt(floor_input, eave_input, ridge_input)
    if fitted is not None:
        floors, eave = fitted
        return {'floors': floors, 'eave_m': eave, 'ridge_m': ridge_input, 'roof_cap_m':ridge_cap,
                'floors_assumed': floor_input is None, 'height_assumed': eave_input is None}, None

    if floor_input is not None and floor_input > floor_cap:
        field, message = 'floors', f'已填 {floor_input:g} 层，当地已知上限为 {floor_cap:g} 层。'
    elif ridge_input is not None and ridge_input > ridge_cap + 1e-8:
        field, message = 'ridge_m', f'已填屋脊 {ridge_input:g} m，当地已知上限为 {ridge_cap:g} m。'
    elif eave_input is not None and eave_input > eave_cap + 1e-8:
        field, message = 'eave_m', f'已填后檐 {eave_input:g} m，当前适用的录入或规则上限为 {eave_cap:g} m。'
    elif eave_input is not None and ridge_input is not None and ridge_input < eave_input - 1e-8:
        field, message = 'ridge_m', f'已填屋脊 {ridge_input:g} m 低于后檐 {eave_input:g} m，请核对两者是否从同一标高基准起算。'
    else:
        count = f'{floor_input:g} 层' if floor_input is not None else '至少 1 层'
        min_eave = (floor_input or 1) * minimum
        field = 'eave_m' if eave_input is not None else 'ridge_m' if ridge_input is not None else 'floors'
        message = f'按当前层高 {minimum:g} m 试算，{count}需至少 {min_eave:g} m 檐高，现有标高或限值无法同时满足。'
        if ridge_input is not None and eave_input is None:
            message += f' 已填屋脊 {ridge_input:g} m，还需给坡屋面留出高度。'

    options = []
    trial = attempt(floor_input, None, ridge_input) if eave_input is not None else None
    if trial:
        options.append({'field': 'eave_m', 'value': trial[1], 'label': f'后檐改为 {trial[1]:.3f} m 后重新核对'})
    trial = attempt(None, eave_input, ridge_input) if floor_input is not None else None
    if trial:
        options.append({'field': 'floors', 'value': trial[0], 'label': f'改为 {trial[0]} 层后重新核对'})
    trial = attempt(floor_input, eave_input, None) if ridge_input is not None else None
    if trial:
        base = eave_input if eave_input is not None else trial[0] * minimum
        proposed = min(ridge_cap, base + preferred_rise)
        if proposed >= base + drawing_rise - 1e-8 and attempt(floor_input, eave_input, proposed):
            options.append({'field': 'ridge_m', 'value': proposed, 'label': f'屋脊改为 {proposed:.3f} m 后重新核对'})
    return None, {'field': field, 'message': message, 'options': options}


def evaluate(drawing, project):
    checks, missing, notes = [], [], []
    result = {'status': 'needs_review', 'label': '待核实', 'checks': checks, 'missing': missing, 'notes': notes,
              'geometry': {'land': [], 'limit': [], 'footprint': [], 'zones': []}, 'vision': None,
              'footprint_size_m': None, 'footprint_generated': False, 'input_required': [], 'design_blocked': False,
              'setback_assumed': False, 'storey_height_assumed': False, 'footprint_comparison': None}
    demo = drawing.get('demo') is True
    result['demo'] = demo
    result['rules_version'] = RULES['verified']
    admin = address_context(project)
    result['administrative'] = {'as_of': admin['as_of'], 'status': admin['status'],
                                'codes': {key: item['code'] if item else None for key, item in admin['selected'].items()}}
    region = project_location(project, admin)
    canonical = [r.removesuffix(t) for r, t in zip(region, ('省', '市', '区', '街道'), strict=True)]
    supported = canonical == ['浙江', '杭州', '萧山', '新街']
    result['reference_point'] = regional_materials(admin, supported)['point']

    def row(label, state, value, basis='', url=''):
        checks.append(dict(label=label, status=state, value=value, basis=basis, url=url))

    def fix(field, message):
        missing.append(message)
        result['input_required'].append({'field': field, 'message': message})

    wall = normalize_courtyard_wall(project)
    result['courtyard_wall'] = {
        'form': wall['form'], 'form_label': wall['form_label'],
        'height_m': wall['height_m'], 'label': wall['label'],
        'is_xinjie': wall['is_xinjie'], 'compliant': wall['compliant'],
        'source': wall['source'], 'warnings': list(wall['warnings']),
        'rule': wall['rule'],
    }

    height_invalid = height_below_baseline = False
    if project.get('construction_type') == 'new':
        height_input = project.get('min_storey_height_m')
        height = number(height_input, low=.1, high=15)
        if height_input in (None, ''):
            result['storey_height_assumed'] = True
            row('方案基准｜最低设计层高', 'needs_review', '概念试算按 3.00 m，设计值待核', '参考 GB 55038-2025 第 4.1.2 条第 1 款', '/standards/R09')
            notes.append('层高留空，概念试算采用 3.00 m。')
        elif height is None:
            height_invalid = True
            fix('min_storey_height_m', '请核对输入的最低设计层高。')
        else:
            height_below_baseline = height < 3.0 - 1e-8
            state = 'exceeded' if height_below_baseline else 'pass'
            row('方案基准｜最低设计层高', state, f'{height:.2f} m / 方案基准 3.00 m', '参考 GB 55038-2025 第 4.1.2 条第 1 款', '/standards/R09')
            if height_below_baseline:
                fix('min_storey_height_m', '最低设计层高低于 3.00 m 方案基准，调整后再生成体块。')

    if project.get('generate_preview') is True:
        row('规范适用性｜住宅项目', 'needs_review', '第 1.0.2 条适用于城镇住宅项目。核对本户类别、属地规定和批准依据。', 'GB 55038-2025 第 1.0.2 条', '/standards/R09')
        row('国家规范｜防火与抗震', 'needs_review', '防火、疏散、防火间距、结构与抗震仍需专项校核。', 'GB 55037-2022、GB 55002-2021 等适用条款', '/standards/R10')
        row('环境｜日照与采光', 'needs_review', '待核真北、窗位、地形和邻房高度，再分别计算日照与采光。', 'GB 55016-2021 建筑环境通用规范', '/standards/R19')
        row('环境｜通风与节能', 'needs_review', '待核季节风、场地遮挡、进排风路径、遮阳和围护结构。', 'GB 55015-2021 建筑节能与可再生能源利用通用规范', '/standards/R18')

    if not all(region):
        missing.append('请填写省、市、县区及乡镇街道。')
    elif not supported:
        result.update(status='uncovered', label='地区暂未覆盖')
        row('地方规则', 'information', '该地区未启用规则包。已录入信息可保留。')
    elif project.get('outside_ring') != 'yes':
        if project.get('outside_ring') == 'no':
            result.update(status='uncovered', label='该范围暂未覆盖')
        missing.append('需核对地块是否位于新街街道绕城范围外。')
        row('地理适用范围', 'needs_review', '绕城范围外是本文适用的前提。', DOC + ' 第一节', SOURCE + '#page=3')
    else:
        row('地理适用范围', 'information', '新街街道绕城外，按确认输入试算。', DOC + ' 第一节', SOURCE + '#page=3')
        wall_row = courtyard_wall_rule_row(project, wall)
        row(wall_row['label'], wall_row['status'], wall_row['value'],
            wall_row['basis'], wall_row['url'])
        if wall['warnings']:
            notes.append('院墙：' + '；'.join(wall['warnings']) + '。报批前按属地规定复核。')
    constraints = RULES['types'].get(str(project.get('house_type'))) if supported and project.get('outside_ring') == 'yes' else None
    if supported and project.get('outside_ring') == 'yes' and not constraints:
        missing.append('请选择独立式、两户联立或多户联排。其他类型待扩充。')

    land = limit = proposed = None
    limit_parts = []
    entries = drawing.get('boundaries')
    if not isinstance(entries, list):
        entries = []
    by_id = {str(b.get('id')): b for b in entries[:30] if isinstance(b, dict)}
    mode = project.get('parcel_mode') or ('boundary' if entries else 'rectangle')
    land_line = by_id.get(str(project.get('land_id'))) if mode == 'boundary' else None
    building_line = by_id.get(str(project.get('building_id'))) if mode == 'boundary' else None
    width = number(project.get('land_width_m'), low=0.1, high=300)
    depth = number(project.get('land_depth_m'), low=0.1, high=300)
    ratio = None
    if mode == 'boundary' and land_line is None:
        fix('land_id' if entries else 'parcel_mode', '选择用地闭合轮廓；没有可用轮廓时可导入图纸或录入界址点。')
    elif mode == 'coordinates' and not project.get('land_coordinates'):
        fix('land_coordinates', '请沿边界依次填写界址点。')
    elif mode == 'rectangle' and (width is None or depth is None):
        fix('land_width_m' if width is None else 'land_depth_m', '请填写矩形地块宽度和进深。')
    elif land_line and drawing.get('type') == 'pdf' and land_line.get('page') and not pdf_calibration(drawing, project, land_line)[0]:
        fix('pdf_edge_length_m' if project.get('pdf_scale_id') == 'edge' and project.get('pdf_edge') not in (None, '') else
            'pdf_edge' if project.get('pdf_scale_id') == 'edge' else 'pdf_scale_id',
            'PDF 轮廓已提取，需选定标注校准比例或补齐已知边长。')
    elif project.get('confirmed') is not True:
        fix('confirmed', '先确认所选边界和测量口径。')
    elif land_line is not None:
        land = polygon(land_line.get('points'))
        if land is None:
            missing.append('选定用地闭合线需修复拓扑。')
        elif drawing.get('type') == 'pdf' and land_line.get('page'):
            ratio, basis = pdf_calibration(drawing, project, land_line)
            if ratio is None:
                land = None
                missing.append('PDF 轮廓已提取，需确认尺寸标注或录入已知标距后计算米制面积。')
            else:
                land = scale(land, xfact=ratio, yfact=ratio, origin=(0, 0))
                row('比例校准', 'information', f'{ratio:.5f} m/图纸点', basis)
        elif project.get('parcel_mode') is None:
            min_x, min_y, max_x, max_y = land.bounds
            if (width is not None and abs(max_x - min_x - width) > .05) or (depth is not None and abs(max_y - min_y - depth) > .05):
                missing.append('手填尺寸与选定用地线外接框不符。请核准输入，软件保持导入线不变。')
    elif mode == 'coordinates':
        land = coordinate_polygon(project.get('land_coordinates'))
        if land is None:
            fix('land_coordinates', '界址点需要至少三个有效米制坐标，并沿边界顺序录入。请检查自交和重复。')
        else:
            row('用地几何', 'information', '按已确认的界址点计算。')
    elif mode == 'rectangle' and width is not None and depth is not None:
        land = box(0, 0, width, depth)
        row('用地几何', 'information', '按确认的宽与进深画矩形试算，需对照正式四至图。')
    else:
        missing.append('请选定用地闭合轮廓、录入界址点，或在矩形录入时补齐长宽。')

    setback_input = project.get('setback_m')
    setback_blank = setback_input in (None, '')
    setback = 0 if setback_blank else number(setback_input, high=30)
    semantic = project.get('setback_included')
    building = polygon(building_line.get('points')) if building_line else None
    if building is not None and ratio:
        building = scale(building, xfact=ratio, yfact=ratio, origin=(0, 0))
    if land is not None:
        row('用地试算面积', 'information', f'{land.area:.2f} m²', '实际许可和宅基地面积上限需另核。')
        if mode != 'rectangle':
            row('地块周长', 'information', f'{land.length:.2f} m', '按闭合轮廓各边相加。')
        if building_line and building_line.get('page') != land_line.get('page'):
            fix('building_id', '用地线和建筑控制线在不同 PDF 页，尚未建立共同坐标。')
        elif building_line and building is None:
            fix('building_id', '选定的建筑控制线未形成有效闭合面。')
        elif building_line and (building_line is land_line or not land.covers(building)):
            fix('building_id', '建筑控制线与用地线重复或越出用地范围，请核对。')
        elif building is not None and semantic == 'yes':
            limit = building
            row('退线口径', 'information', '经确认，建筑控制线已含退线，直接使用该线。')
        elif setback is None:
            fix('setback_m', '退线留空按 0 m 试算，填写时请输入 0–30 m。')
        else:
            inner = land if setback == 0 else land.buffer(-setback, join_style='mitre')
            if building is not None:
                inner = inner.intersection(building)
            if inner.is_empty or inner.geom_type not in ('Polygon', 'MultiPolygon'):
                state = 'exceeded' if inner.is_empty else 'needs_review'
                row('拟可建范围', state, '当前退线输入下没有可用区域。', '独立道路、河道或不等距退让需用批准附图处理。')
            else:
                if inner.geom_type == 'MultiPolygon':
                    limit_parts = sorted(inner.geoms, key=lambda area: area.area, reverse=True)
                    limit = limit_parts[0]
                    row('连续可建片区', 'information', f'退线后有 {len(limit_parts)} 个片区，单栋建筑在一个片区内试放。')
                else:
                    limit = inner
                if setback_blank:
                    result['setback_assumed'] = True
                    row('退线口径', 'needs_review', '留空，统一退线暂按 0 m 试算。', '法定退线以批准资料为准。')
                    notes.append('统一退线留空，概念试算采用 0 m，法定退线待核。')
                elif building is not None and semantic not in ('yes', 'no'):
                    row('退线口径', 'needs_review', f'取所选控制线和用地 {setback:g} m 退线范围的交集试算。', '控制线是否已含退线待核。')
                else:
                    row('退线口径', 'information', f'用已录入统一退线 {setback:g} m 试算。', '范围的法定依据由项目材料确认。')

        entries = drawing.get('site_context')
        if land_line and isinstance(entries, list):
            candidates = [entry for entry in entries[:120] if isinstance(entry, dict) and entry.get('page') == land_line.get('page')]
            road_count = sum(entry.get('kind') in ('road', 'road_surface') for entry in candidates)
            if road_count:
                row('图上道路与路面', 'information', f'{road_count} 处可见标注或线位候选', '道路宽度、法定退让及沿路开口条件待核。')
            neighbors = []
            for candidate in candidates:
                shape = polygon(candidate.get('points')) if candidate.get('kind') == 'building' else None
                if shape is None:
                    continue
                if ratio:
                    shape = scale(shape, xfact=ratio, yfact=ratio, origin=(0, 0))
                if not land.intersection(shape).area:
                    neighbors.append(land.distance(shape))
            if neighbors:
                row('用地至邻房轮廓候选', 'information', f'最近图测间距约 {min(neighbors):.2f} m', '按同图坐标测算。实际邻房、消防与采光间距待核。')

    w = number(project.get('footprint_width_m'), low=0.1, high=150)
    h = number(project.get('footprint_depth_m'), low=0.1, high=150)
    specified_width, specified_depth = w, h
    follow_edge = project.get('footprint_mode') == 'site_edge'
    footprint_limit = number(project.get('footprint_limit_m2'), low=.1, high=10000)
    floor_area_limit = number(project.get('floor_area_limit_m2'), low=.1, high=100000)
    rule_footprint = constraints['footprint'] if constraints else None
    effective_footprint = (min(rule_footprint, footprint_limit)
                           if rule_footprint is not None and footprint_limit is not None
                           else footprint_limit if footprint_limit is not None else rule_footprint)
    maximum_area = effective_footprint if effective_footprint else math.inf
    result['footprint_area_limit_m2'] = effective_footprint
    result['footprint_limit_requested_m2'] = footprint_limit
    result['floor_area_limit_m2'] = floor_area_limit
    heights, issue = resolve_heights(project, constraints)
    result.update(heights=heights, height_issue=issue)
    if issue and not (height_invalid or height_below_baseline):
        fix(issue['field'], issue['message'])
    floors = heights['floors'] if heights else number(project.get('floors'), low=1, high=20)
    eave = heights['eave_m'] if heights else number(project.get('eave_m'), low=.1, high=100)
    ridge = heights['ridge_m'] if heights else number(project.get('ridge_m'), low=.1, high=120)
    generate_preview = project.get('generate_preview') is True
    auto_target = None
    if w is None and h is None and generate_preview:
        from program_budget import auto_footprint_target
        auto_target = auto_footprint_target(project, floors)
        result['auto_footprint_target_m2'] = auto_target
        notes.append(f'自动试拟体块按户内程序目标约 {auto_target:g} ㎡ 试排（可在“拟建体块”改宽深或设上限，非法规上限）。')
    # The auto target is a design guide, not a statutory limit; legal limits remain in
    # footprint_area_limit_m2. Use the tighter of the two for the automatically fitted preview.
    layout_max_area = min(maximum_area, auto_target) if auto_target is not None else maximum_area
    if limit is not None and not height_invalid and not (generate_preview and height_below_baseline):
        dx = number(project.get('dx_m'), low=-300, high=300) or 0
        dy = number(project.get('dy_m'), low=-300, high=300) or 0
        if w is not None and h is not None:
            for part in limit_parts or [limit]:
                center = part.representative_point()
                candidate = box(center.x + dx - w / 2, center.y + dy - h / 2,
                                center.x + dx + w / 2, center.y + dy + h / 2)
                if part.covers(candidate):
                    limit, proposed = part, candidate
                    break
                if proposed is None:
                    proposed = candidate
        elif generate_preview:
            candidates = [(part, fit_preview(part, w, h, dx, dy, layout_max_area)) for part in limit_parts or [limit]]
            best = max((candidate for candidate in candidates if candidate[1] is not None),
                       key=lambda candidate: (fits_house_layout(candidate[1][1], candidate[1][2]),
                                              candidate[1][0].area), default=None)
            if best is not None:
                limit, (proposed, w, h) = best
                result['footprint_generated'] = True
                notes.append('投影为按当前试算范围自动试拟的示意体块，可展开「拟建体块」调整。')
            else:
                missing.append('当前可建范围和已填参数下未找到可放置的体块。请核对退线或调整已填的尺寸和位移。')
    elif limit is None and (w is None or h is None):
        notes.append('补齐边界核对所需的信息后，可自动试拟体块。')

    if follow_edge and proposed is not None and limit.covers(proposed):
        alternative = fit_along_site_edge(limit, proposed, specified_width, specified_depth, layout_max_area)
        if alternative is None:
            notes.append('当前边界、尺寸和面积上限下未找到可扩大使用面积的斜边方案，图中保留方正方案供核对。')
        else:
            result['footprint_comparison'] = {'rectangle': outline(proposed), 'rectangle_m2': round(proposed.area, 2),
                                              'site_edge_m2': round(alternative.area, 2),
                                              'gain_m2': round(alternative.area - proposed.area, 2)}
            proposed = alternative
            x0, y0, x1, y1 = alternative.bounds
            w, h = x1 - x0, y1 - y0
            notes.append('斜边方案沿已核对的试算范围裁切，保留方正主体。本图表达建筑落位与边长供比选。')

    if proposed is not None:
        result['footprint_size_m'] = [w, h]
        overshoot = proposed.difference(limit).area
        row('建筑投影与可建范围', 'exceeded' if not limit.covers(proposed) else 'pass',
            f'{"越出" if overshoot > 1e-8 else "超出面积"} {overshoot:.2f} m²', '按当前确认边界做几何比较。')

    footprint_area = proposed.area if proposed is not None else (w * h if w is not None and h is not None else None)
    # Preserve storeys. The full-stack estimate cannot account for setbacks.
    floor_area = footprint_area * floors if footprint_area is not None and floors is not None else None

    if constraints:
        clause = DOC + ' ' + constraints['clause']
        area = proposed.area if proposed is not None else w * h if w is not None and h is not None else None
        values = [('建筑占地（含计入的外挑）', area, 'footprint', 'm²'),
                  ('层数', floors, 'floors', '层'), ('后檐高度', eave, 'eave', 'm'), ('坡屋顶总高度', ridge, 'ridge', 'm')]
        for label, given, key, unit in values:
            ceiling = constraints[key]
            basis = clause
            if key == 'eave' and project.get('house_type') == 'row':
                basis += '，包含架空层高度'
            if key == 'floors' and constraints['principle']:
                basis += '，原则上限，例外须核实'
            state = 'information' if given is None else ('exceeded' if given > ceiling + 1e-8 else 'pass')
            assumed = heights and ((key == 'floors' and heights['floors_assumed']) or (key == 'eave' and heights['height_assumed']))
            value = f'{given:g} / {ceiling:g} {unit}' if given is not None else f'上限 {ceiling:g} {unit}，拟建值选填'
            if assumed:
                value += '（试排）'
            if given is not None and given > ceiling + 1e-8:
                value += f'，超 {given - ceiling:g} {unit}'
                field = {'footprint': 'footprint_width_m', 'floors': 'floors', 'eave': 'eave_m', 'ridge': 'ridge_m'}[key]
                if not issue or issue['field'] != field:
                    fix(field, f'「{label}」超过当地规则的 {ceiling:g} {unit}，请核对并调整。')
            row(label, state, value, basis, SOURCE + '#page=8')
        if project.get('house_type') in ('detached', 'pair'):
            stilt = project.get('stilt')
            stilt_state = {'yes': 'exceeded', 'no': 'pass'}.get(stilt, 'information')
            stilt_value = {'yes': '拟设置架空层，超过一般标准', 'no': '当前方案底层无架空层'}.get(stilt, '底层一般不得设架空层，拟建值选填')
            row('底层架空', stilt_state, stilt_value, clause, SOURCE + '#page=8')
        if project.get('basement') is True:
            row('地下空间', 'needs_review', '默认限制下不予放行；确有需要进行方案论证。',
                DOC + ' 六（二）', SOURCE + '#page=8')
            missing.append('地下空间需取得适用的论证及许可信息。')
        else:
            row('地下空间', 'information', '当前方案未申请地下室。', DOC + ' 六（二）', SOURCE + '#page=8')

    if footprint_limit is not None:
        state = 'information' if footprint_area is None else ('exceeded' if footprint_area > footprint_limit + 1e-8 else 'pass')
        value = (f'{footprint_area:.2f} / {footprint_limit:g} m²' if footprint_area is not None
                 else f'上限 {footprint_limit:g} m²，拟建占地待定')
        if state == 'exceeded':
            value += f'，超 {footprint_area - footprint_limit:.2f} m²'
            fix('footprint_width_m', f'「占地面积」{footprint_area:.2f} m² 超过上限 {footprint_limit:g} m²，请减小体块或调整上限。')
        row('占地面积上限（自设）', state, value,
            '按建筑外墙外包水平投影（含外挑投影）核对；自设上限优先于当地规则的占地限值。', '')
    if floor_area_limit is not None:
        state = 'information' if floor_area is None else ('exceeded' if floor_area > floor_area_limit + 1e-8 else 'pass')
        value = (f'{floor_area:.2f} / {floor_area_limit:g} m²（所有层相加）' if floor_area is not None
                 else f'上限 {floor_area_limit:g} m²，层数或占地面积待定')
        if state == 'exceeded':
            value += f'，超 {floor_area - floor_area_limit:.2f} m²'
            state='needs_review'
            value += '，进入方案台试排顶层退台与较小基底，按分层实算复核'
        row('建筑面积上限（自设，所有层相加）', state, value,
            '按 GB/T 50353-2013 口径简化：各层外墙外围水平面积之和；结构层高≥2.20m 计全、<2.20m 计半；露台不计、阳台计 1/2。此处按试排层数×占地面积估算，方案阶段按实际各层轮廓核定。', '')

    if not demo:
        missing.append('需核对村庄规划、实际四至、邻里间距、宅基地额度及本户批准条件。')
        if supported and project.get('outside_ring') == 'yes':
            row('审批与专项', 'needs_review', '需根据批准资料核实邻房间距及退让。', DOC + ' 六（四）', SOURCE + '#page=8')
    if number(project.get('household_count'), low=1, high=100) is None:
        missing.append('家庭实际居住人数待补。')
    if number(project.get('eligible_count'), high=100) is None:
        missing.append('宅基地资格权人数待补，以主管部门核实为准。')
    if demo:
        notes.append('这是合成案例，面积、退距与气象示意用于产品验收。')
        result['vision'] = demo_solar(eave, proposed)
    if project.get('courtyard'):
        notes.append('院落偏好已记录。可按实际边界试调留院位置，排水与景观须结合现场。')
    if project.get('parking'):
        notes.append('停车偏好已记录。车道宽度、转弯及沿路开口许可须另核。')
    if project.get('elderly') or project.get('accessible'):
        notes.append('优先考虑一层老人房及同层卫生间；坡道、门净宽、转弯空间须设计复核。')
    notes.append('概念方案图。结构、防火、采光日照、无障碍和专项图纸仍需专业校核。')
    if generate_preview and any(item['status'] == 'exceeded' for item in checks):
        proposed = None
        result.update(design_blocked=True, footprint_size_m=None, footprint_generated=False, footprint_comparison=None, vision=None)
    result['geometry'] = {'land': outline(land), 'limit': outline(limit), 'footprint': outline(proposed),
                          'zones': conceptual_zones(proposed, project)
                          if proposed is not None and limit.covers(proposed) and not result['footprint_comparison'] else []}
    if result['footprint_comparison']:
        result['geometry']['layout_core'] = result['footprint_comparison']['rectangle']
    if limit_parts:
        result['geometry']['limit_parts'] = [outline(part) for part in limit_parts]
    result['joint_search_allowed'] = bool(
        land is not None and limit is not None and issue is None
        and all(item['status'] != 'exceeded' or item['label'] == '建筑投影与可建范围' for item in checks)
    )
    if result['status'] == 'uncovered':
        return result
    if any(c['status'] == 'exceeded' for c in checks):
        result.update(status='exceeded', label='有指标或位置超限')
    elif missing or any(c['status'] == 'needs_review' for c in checks):
        result.update(status='needs_review', label='待核实')
    elif proposed is not None:
        result.update(status='concept', label='概念预检已完成')
    else:
        result.update(status='concept', label='已列出适用约束')
    return result
