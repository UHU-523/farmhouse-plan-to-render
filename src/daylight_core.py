"""后端日照估算：太阳位置 + 窗户直射光斑 + 每日直射时长。

与前端 daylight.js 同源（几何晴空直射、每 10 分钟采样、不考共墙/邻房/地形/遮阳）。
用于给评分函数提供「重点房间（卧室/起居）直射光照」维度，使室内阳光照射区域进入方案评分。
"""
from __future__ import annotations

from math import asin, atan2, cos, degrees, pi, radians, sin, tan

# 房间净矩形 [x0,y0,x1,y1]，窗户 facade in n/e/s/w
_DIR = {'n': (0, 1), 's': (0, -1), 'e': (1, 0), 'w': (-1, 0)}


def solar_position(day_of_year, minutes, lat, lon):
    """NOAA 简化太阳位置：返回 (altitude_deg, azimuth_deg)，azimuth 从北顺时针。"""
    # 太阳赤纬（弧度）
    gamma = 2 * pi / 365 * (day_of_year - 1)
    decl = (0.006918 - 0.399912 * cos(gamma) + 0.070257 * sin(gamma)
            - 0.006758 * cos(2 * gamma) + 0.000907 * sin(2 * gamma)
            - 0.002697 * cos(3 * gamma) + 0.00148 * sin(3 * gamma))
    # 真太阳时（小时），经度时差简化为 4 分钟/度；默认 +8 时区（北京时间）
    solar_time = minutes / 60 + (lon - 120) / 15
    hour_angle = radians(15 * (solar_time - 12))
    lat_r = radians(lat)
    alt = asin(sin(lat_r) * sin(decl) + cos(lat_r) * cos(decl) * cos(hour_angle))
    cos_az = (sin(decl) - sin(alt) * sin(lat_r)) / (cos(alt) * cos(lat_r) + 1e-9)
    cos_az = max(-1, min(1, cos_az))
    az = acos_safe(cos_az)
    if hour_angle > 0:  # 下午，方位角从北顺时针
        az = 2 * pi - az
    return degrees(alt), degrees(az)


def acos_safe(x):
    from math import acos
    return acos(max(-1, min(1, x)))


def _clip(points, axis, value, sign):
    result = []
    for i in range(len(points)):
        a, b = points[i], points[(i + 1) % len(points)]
        inside_a = sign * (a[axis] - value) >= 0
        inside_b = sign * (b[axis] - value) >= 0
        if inside_a:
            result.append(a)
        if inside_a != inside_b:
            t = (value - a[axis]) / (b[axis] - a[axis])
            result.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
    return result


def floor_patch(window, room, sun_alt, sun_az, north):
    """窗户直射光斑投影到室内地面（多边形顶点），与前端 daylight.js 一致。"""
    if sun_alt <= 0.1 or sun_alt >= 89.99:
        return []
    local = radians(sun_az - north)
    east, forward = sin(local), cos(local)
    nx, ny = _DIR[window['facade']]
    incidence = nx * east + ny * forward
    if incidence <= 0.001:
        return []
    a, b, c, d = room
    x0, y0, x1, y1 = window['at']
    y = d if ny > 0 else b
    x = c if nx > 0 else a
    start = [max(x0, a), y] if ny else [x, max(y0, b)]
    end = [min(x1, c), y] if ny else [x, min(y1, d)]
    if start[0 if ny else 1] >= end[0 if ny else 1]:
        return []
    thickness = (y1 - y0) if ny else (x1 - x0)
    slide = -thickness * (east if ny else forward) / incidence
    parallel = 0 if ny else 1
    start[parallel] += max(0, slide)
    end[parallel] += min(0, slide)
    if start[parallel] >= end[parallel]:
        return []
    pitch = tan(radians(sun_alt))
    sill = window.get('sill', 0.9)
    head = window.get('head', 2.1)
    def punch(p, h):
        return [p[0] - east * h / pitch, p[1] - forward * h / pitch]
    ring = [punch(start, sill), punch(end, sill), punch(end, head), punch(start, head)]
    for axis, value, sign in ((0, a, 1), (1, b, 1), (0, c, -1), (1, d, -1)):
        ring = _clip(ring, axis, value, sign)
    area = abs(sum(ring[i][0] * ring[(i + 1) % len(ring)][1] - ring[i][1] * ring[(i + 1) % len(ring)][0]
                   for i in range(len(ring)))) / 2
    return ring if area >= 0.005 else []


def daily_sun(level, day_of_year, lat, lon, north, step=10):
    """每个房间的每日直射分钟数。返回 minutes 列表（按 level['rooms'] 索引）。"""
    rooms = level['rooms']
    minutes = [0] * len(rooms)
    openings = level.get('openings') or []
    for t in range(step // 2, 1440, step):
        alt, az = solar_position(day_of_year, t, lat, lon)
        if alt <= 0:
            continue
        lit = set()
        for opening in openings:
            if opening.get('type') != 'window' or opening.get('room') is None:
                continue
            room = rooms[opening['room']]
            rect = room.get('net_rect')
            if not rect:
                continue
            if floor_patch(opening, rect, alt, az, north):
                lit.add(opening['room'])
        for room_index in lit:
            minutes[room_index] += step
    return minutes


def room_sun_exposure(level, day_of_year, lat, lon, north):
    """重点房间（卧室/起居）的平均每日直射时长（小时），用于评分。"""
    minutes = daily_sun(level, day_of_year, lat, lon, north)
    targets = [i for i, room in enumerate(level['rooms']) if room['name'] in _SUN_ROOMS or _use(room['name']) in ('bedroom', 'living')]
    if not targets:
        return 0.0
    return sum(minutes[i] for i in targets if i < len(minutes)) / 60 / len(targets)


_SUN_ROOMS = {'客厅', '客餐厅', '起居室', '家庭厅', '卧室', '老人房', '主卧', '次卧', '书房'}


def _use(name):
    if name in ('卧室', '老人房', '主卧', '次卧'):
        return 'bedroom'
    if name in ('客厅', '客餐厅', '起居室', '家庭厅'):
        return 'living'
    return 'other'
