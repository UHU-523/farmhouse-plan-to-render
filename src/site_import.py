# -*- coding: utf-8 -*-
"""建筑常用格式的场地/红线导入：GeoJSON、KML/KMZ、SHP(zip)、CSV/TXT 界址点。

统一输出与 core.extract_dxf 的 boundaries 一致：
{id, layer, color, linetype, role, points, area_m2, perimeter_m}
坐标统一平移到本地原点（min_x/min_y -> 0,0），原始坐标范围写入 evidence。
"""
from __future__ import annotations

import csv
import io
import json
import zipfile
from xml.etree import ElementTree

from shapely.geometry import LineString, MultiPolygon, Polygon


def _norm(points, evidence):
    """points: [[x, y], ...] 米制；平移到本地原点并返回闭合多边形。"""
    if len(points) < 3:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    ox, oy = min(xs), min(ys)
    pts = [[x - ox, y - oy] for x, y in points]
    poly = Polygon(pts)
    if not poly.is_valid or poly.area <= 0:
        if poly.is_valid is False:
            fixed = poly.buffer(0)
            if isinstance(fixed, Polygon) and fixed.area > 0:
                poly = fixed
                pts = [[x, y] for x, y in poly.exterior.coords]
            else:
                return None
        else:
            return None
    evidence.append(f'源坐标范围 x[{min(xs):.3f}~{max(xs):.3f}] y[{min(ys):.3f}~{max(ys):.3f}]，已平移到本地原点。')
    return pts, poly


def _boundary(uid, pts, poly, role, layer='', evidence=None, color=1, linetype='CONTINUOUS'):
    return {'id': uid, 'layer': layer or f'{role}候选', 'color': color, 'linetype': linetype,
            'role': role, 'points': [[round(x, 4), round(y, 4)] for x, y in pts],
            'area_m2': round(poly.area, 4), 'perimeter_m': round(poly.length, 4)}


def _ring_pts(coords):
    """GeoJSON 坐标 -> 点列表（自动闭合、去重末点）。"""
    pts = [[float(c[0]), float(c[1])] for c in coords]
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts.pop()
    return pts


def _to_meters(candidates, evidence):
    """经纬度坐标（度）转本地米；投影/米制坐标原样保留。"""
    import math
    out = []
    for pts in candidates:
        if not pts:
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        if max(abs(x) for x in xs) <= 200 and max(abs(y) for y in ys) <= 100:
            x0, y0 = xs[0], ys[0]
            lat0 = math.radians(sum(ys) / len(ys))
            kx = 111320.0 * math.cos(lat0)
            ky = 110540.0
            out.append([[(x - x0) * kx, (y - y0) * ky] for x, y in pts])
            evidence.append(f'经纬度坐标（WGS84 度）已按本地投影近似转为米（中心纬度 {math.degrees(lat0):.3f}°）。')
        else:
            out.append(pts)
    return out


def _polygon_area_key(pts):
    try:
        return Polygon(pts).area
    except Exception:
        return -1.0


def from_geojson(data: bytes):
    doc = json.loads(data.decode('utf-8-sig'))
    candidates = []

    def collect(geom):
        if isinstance(geom, dict):
            kind = geom.get('type')
            if kind == 'Polygon':
                candidates.append(_ring_pts(geom['coordinates'][0]))
            elif kind == 'MultiPolygon':
                for part in geom['coordinates']:
                    candidates.append(_ring_pts(part[0]))
            elif kind == 'Feature':
                collect(geom.get('geometry'))
            elif kind == 'FeatureCollection':
                collect(geom.get('features'))
            elif kind == 'GeometryCollection':
                collect(geom.get('geometries'))
        elif isinstance(geom, list):
            for item in geom:
                collect(item)

    if isinstance(doc, dict) and doc.get('type') in ('FeatureCollection', 'Feature', 'Polygon',
                                                      'MultiPolygon', 'GeometryCollection'):
        collect(doc)
    else:
        collect(doc.get('features') or doc.get('geometries') or []) if isinstance(doc, dict) else collect(doc)
    return candidates


def from_kml(data: bytes):
    root = ElementTree.fromstring(data)
    candidates = []
    for poly in root.iter():
        tag = poly.tag.rsplit('}', 1)[-1].lower()
        if tag != 'polygon':
            continue
        for ring in poly.iter():
            if ring.tag.rsplit('}', 1)[-1].lower() != 'linearring' and ring.tag.rsplit('}', 1)[-1].lower() != 'outerboundaryis':
                pass
        outer = poly.findall('.//{*}outerBoundaryIs')
        if not outer:
            outer = poly.findall('.//{http://www.opengis.net/kml/2.2}outerBoundaryIs')
        for item in outer:
            ring = item.find('.//{*}LinearRing')
            if ring is None:
                ring = item.find('.//{http://www.opengis.net/kml/2.2}LinearRing')
            if ring is not None and ring.find('.//{*}coordinates') is not None:
                text = ring.find('.//{*}coordinates').text or ''
            elif ring is not None and ring.find('.//{http://www.opengis.net/kml/2.2}coordinates') is not None:
                text = ring.find('.//{http://www.opengis.net/kml/2.2}coordinates').text or ''
            else:
                text = ''
            pts = []
            for chunk in text.replace('\n', ' ').replace('\t', ' ').strip().split():
                if chunk.count(',') >= 2:
                    x, y, _ = chunk.split(',', 2)
                    pts.append([float(x), float(y)])
            if len(pts) >= 3:
                candidates.append(pts)
    return candidates


def _shp_zip(data: bytes):
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = zf.namelist()
        shp = next((n for n in names if n.lower().endswith('.shp')), None)
        if shp is None:
            return []
        shx = next((n for n in names if n.lower().endswith('.shx')), shp[:-4] + '.shx')
        dbf = next((n for n in names if n.lower().endswith('.dbf')), None)
        try:
            import shapefile as pyshp
        except ImportError:
            return None
        reader = pyshp.Reader(shp=io.BytesIO(zf.read(shp)), shx=io.BytesIO(zf.read(shx)) if shx in names else None,
                              dbf=io.BytesIO(zf.read(dbf)) if dbf else None)
        candidates = []
        for record in reader.iterShapeRecords():
            if record.shape.shapeType != 5:
                continue
            for pts in record.shape.points:  # PolygonZ 等也兼容
                pass
            candidates.append(record.shape.points)
        return candidates


def from_csv_points(data: bytes):
    text = data.decode('utf-8-sig', errors='replace')
    pts = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        parts = [p.strip() for p in line.replace('，', ',').split(',')]
        nums = []
        for p in parts:
            try:
                nums.append(float(p))
            except ValueError:
                break
        else:
            if len(nums) == 2:
                pts.append(nums)
            elif len(nums) >= 3:
                pts.append(nums[:2])
            continue
        # 点号 x y 形式
        try:
            x, y = float(parts[1]), float(parts[2])
            pts.append([x, y])
        except (ValueError, IndexError):
            continue
    return pts


def parse_import(filename: str, data: bytes):
    """按扩展名解析，返回 (boundaries, evidence, warnings)。"""
    evidence, warnings = [], []
    name = filename.lower()
    candidates = []

    if name.endswith('.zip'):
        inner = _shp_zip(data)
        if inner is None:
            raise ValueError('包内 .shp 需要 shapefile 解析库（pyshp），请安装后重试。')
        if inner:
            candidates = inner
            evidence.append('ZIP 内 SHP 多边形已读取。')
        else:
            warnings.append('ZIP 内未找到 .shp。支持 shapefile 三件套（.shp/.shx/.dbf）打包的 zip。')
    elif name.endswith('.geojson') or name.endswith('.json'):
        candidates = from_geojson(data)
        evidence.append('GeoJSON 几何已读取。')
    elif name.endswith('.kml'):
        candidates = from_kml(data)
        evidence.append('KML 面要素已读取。')
    elif name.endswith('.kmz'):
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            kml = next((n for n in zf.namelist() if n.lower().endswith('.kml')), None)
            if kml is None:
                raise ValueError('KMZ 内未找到 .kml。')
            candidates = from_kml(zf.read(kml))
        evidence.append('KMZ 内 KML 面要素已读取。')
    elif name.endswith('.csv') or name.endswith('.txt'):
        pts = from_csv_points(data)
        if len(pts) >= 3:
            candidates = [pts]
            evidence.append(f'界址点表读取 {len(pts)} 点（按顺序闭合）。')
        else:
            raise ValueError('未识别出至少 3 个界址点。格式：每行 x,y 或 点号,x,y。')
    else:
        raise ValueError('暂不支持该格式。支持：DXF、PDF、GeoJSON、KML/KMZ、SHP(zip)、CSV/TXT 界址点。')

    if not candidates:
        raise ValueError('文件内未找到闭合面要素（Polygon/面要素）。')
    candidates = _to_meters(candidates, evidence)

    # 每个候选面 → boundary；按面积取最大作为用地红线主候选
    boundaries = []
    for idx, pts in enumerate(candidates):
        if len(pts) < 3:
            continue
        norm = _norm(pts, evidence)
        if norm is None:
            warnings.append(f'第 {idx + 1} 个面要素几何无效，已跳过。')
            continue
        npts, poly = norm
        boundaries.append(_boundary(f'{name}#{idx + 1}', npts, poly, 'land', layer='导入面要素'))
    if not boundaries:
        raise ValueError('所有面要素均无效，请核查坐标与闭合性。')

    # 最大面 = 用地红线；其余小面若面积不足其 30% 且 ≤300㎡ 视为建筑控制线候选
    boundaries.sort(key=lambda b: -b['area_m2'])
    biggest = boundaries[0]
    biggest['role'] = 'land'
    biggest['layer'] = '用地红线（导入）'
    for row in boundaries[1:]:
        if row['area_m2'] <= max(300.0, biggest['area_m2'] * 0.3):
            row['role'] = 'building'
            row['layer'] = '建筑控制线候选（导入）'
    evidence.append(f'导入 {len(boundaries)} 个面要素；最大面 {biggest["area_m2"]:.1f} ㎡ 设为用地红线候选。')
    return boundaries, evidence, warnings
