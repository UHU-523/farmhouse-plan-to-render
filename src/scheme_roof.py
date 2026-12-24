"""Project the scheme roof onto the drawing set.

规则（近矩形）地块：农房常规双坡顶，屋脊沿开间（面宽）方向，两端为山墙；
异形地块：等坡四坡顶（直骨架求解），任意轮廓几何成立。
坡度由录入的檐口标高与屋顶控制总高确定。
"""
from math import dist, isfinite
from threading import Lock

from py_straight_skeleton import compute_skeleton
from shapely import remove_repeated_points
from shapely.affinity import translate
from shapely.geometry import LineString, Polygon, box
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

# The upstream solver resets process-wide vertex and event counters.
_solver_lock = Lock()


def _height_above_eave(a, b, point, pitch):
    dx, dy = b[0] - a[0], b[1] - a[1]
    return ((point[1] - a[1]) * dx - (point[0] - a[0]) * dy) * pitch / dist(a[:2], b[:2])


def _slope_roof_hip(shape, eave, ridge):
    """等坡四坡屋面（直骨架），保留给异形轮廓。"""
    ox, oy = shape.bounds[:2]
    shell = orient(remove_repeated_points(translate(shape, xoff=-ox, yoff=-oy)).simplify(1e-7))
    with _solver_lock:
        skeleton = compute_skeleton(list(shell.exterior.coords[:-1]),
                                    [list(hole.coords[:-1]) for hole in shell.interiors])
        face_ids = skeleton.get_faces()
    run = max(node.time for node in skeleton.nodes)
    if not isfinite(run) or run <= 0:
        raise ValueError('屋面没有有效的坡面进深')
    pitch = (ridge - eave) / run
    nodes = [(node.position.x, node.position.y, eave + pitch * node.time) for node in skeleton.nodes]
    faces = [[nodes[i] for i in face[:-1]] for face in face_ids]
    projected = [Polygon([p[:2] for p in face]) for face in faces]
    area = max(1e-5, shell.area * 1e-7)
    if (not projected or any(not face.is_valid or face.area <= 0 for face in projected)
            or abs(sum(face.area for face in projected) - shell.area) > area
            or unary_union(projected).symmetric_difference(shell).area > area):
        raise ValueError('屋面试排未通过边界和面积校核')
    for face in faces:
        a, b = face[:2]
        if any(abs(eave + _height_above_eave(a, b, p, pitch) - p[2]) > .002 for p in face):
            raise ValueError('屋面折线标高不一致')
    return {
        'type': 'hip',
        'axis': None,
        'eave': eave,
        'ridge': ridge,
        'pitch': pitch,
        'bounds': shape.bounds,
        'faces': [[(x + ox, y + oy, z) for x, y, z in face] for face in faces],
        'gables': [],
        'ridgeline': [],
        '_hip_folds': [((a.position.x + ox, a.position.y + oy, eave + pitch * a.time),
                        (b.position.x + ox, b.position.y + oy, eave + pitch * b.time))
                       for a, b in skeleton.arc_iterator()],
    }


def slope_roof(shape, eave, ridge, along=0, kind=None):
    """双坡屋面（规则地块，屋脊沿 along 轴，两端为山墙）或等坡四坡（异形地块）。

    返回 {'type', 'axis', 'eave', 'ridge', 'pitch', 'bounds', 'faces', 'gables',
    'ridgeline'}，faces 每个面的前两点为檐口边。几何不成立时抛 ValueError。
    """
    if not (isfinite(eave) and isfinite(ridge) and ridge > eave + .01):
        raise ValueError('屋面总高不大于檐口，无法生成坡屋面')
    x0, y0, x1, y1 = shape.bounds
    if x1 - x0 <= .01 or y1 - y0 <= .01:
        raise ValueError('建筑轮廓无效，无法生成坡屋面')
    if kind=='twin' and shape.equals(box(x0,y0,x1,y1)):
        c=(y0+y1)/2 if along==0 else (x0+x1)/2
        halves=([box(x0,y0,x1,c),box(x0,c,x1,y1)] if along==0 else
                [box(x0,y0,c,y1),box(c,y0,x1,y1)])
        roofs=[slope_roof(b,eave,ridge,along) for b in halves]
        return dict(type='twin',axis=along,eave=eave,ridge=ridge,pitch=roofs[0]['pitch'],
                    bounds=shape.bounds,parts=roofs,ridgeline=[],
                    faces=[f for r in roofs for f in r['faces']],gables=[g for r in roofs for g in r['gables']])
    if kind=='hip' or not shape.equals(box(x0, y0, x1, y1)):
        # 凹形、L 形、斜边等轮廓：双坡山墙会悬空，退回等坡四坡
        return _slope_roof_hip(shape, eave, ridge)
    if along == 1:
        c = (x0 + x1) / 2
        faces = [
            [(x0, y0, eave), (x0, y1, eave), (c, y1, ridge), (c, y0, ridge)],
            [(x1, y1, eave), (x1, y0, eave), (c, y0, ridge), (c, y1, ridge)],
        ]
        gables = [
            [(x0, y0, eave), (c, y0, ridge), (x1, y0, eave)],
            [(x0, y1, eave), (c, y1, ridge), (x1, y1, eave)],
        ]
        ridge_line = [(c, y0, ridge), (c, y1, ridge)]
        run = (x1 - x0) / 2
    else:
        c = (y0 + y1) / 2
        faces = [
            [(x0, y0, eave), (x1, y0, eave), (x1, c, ridge), (x0, c, ridge)],
            [(x1, y1, eave), (x0, y1, eave), (x0, c, ridge), (x1, c, ridge)],
        ]
        gables = [
            [(x0, y0, eave), (x0, c, ridge), (x0, y1, eave)],
            [(x1, y0, eave), (x1, c, ridge), (x1, y1, eave)],
        ]
        ridge_line = [(x0, c, ridge), (x1, c, ridge)]
        run = (y1 - y0) / 2
    return {
        'type': 'gable',
        'axis': along,
        'eave': eave,
        'ridge': ridge,
        'pitch': (ridge - eave) / run,
        'bounds': (x0, y0, x1, y1),
        'faces': faces,
        'gables': gables,
        'ridgeline': ridge_line,
    }


def roof_section(roof, section, eave):
    """剖面线（x=常数，与当前出图约定一致）与屋面的交线，逐面返回 [(y, 标高), ...]。"""
    if roof['type']=='twin':
        for part in roof['parts']:
            yield from roof_section(part,section,eave)
        return
    if roof['type'] == 'hip':
        for face in roof['faces']:
            a, b = face[:2]
            for span in pieces(Polygon([p[:2] for p in face]).intersection(section), 'LineString'):
                yield [(y, eave + _height_above_eave(a, b, (x, y), roof['pitch']))
                       for x, y in span.coords]
        return
    axis = roof['axis']
    cut_x = section.coords[0][0] if section.geom_type == 'LineString' else None
    for face in roof['faces']:
        span = Polygon([p[:2] for p in face]).intersection(section)
        if span.is_empty:
            continue
        parts = [span] if span.geom_type == 'LineString' else [
            g for g in span.geoms if g.geom_type == 'LineString']
        for part in parts:
            pts = list(part.coords)
            ys = sorted(p[1] for p in pts)
            if axis == 1 and cut_x is not None:
                # 屋脊沿 y：剖切处标高恒定（屋脊平行于剖面方向）
                bx0, _, bx1, _ = roof['bounds']
                c = (bx0 + bx1) / 2
                f = 1.0 - abs(cut_x - c) / max(c - bx0, bx1 - c, 1e-6)
                f = min(1.0, max(0.0, f))
                z = eave + (roof['ridge'] - eave) * f
                yield [(ys[0], z), (ys[-1], z)]
            else:
                # 屋脊沿 x：标高随 y 从檐口升到屋脊再回落
                y_eave = face[0][1]
                y_ridge = face[2][1]
                run = abs(y_ridge - y_eave)
                if run < 1e-6:
                    continue
                out = []
                for y in (ys[0], ys[-1]):
                    f = min(1.0, max(0.0, (y - y_eave) / (y_ridge - y_eave)))
                    out.append((y, eave + (roof['ridge'] - eave) * f))
                yield out


def roof_elevation(roof, axis, sign):
    """沿 axis 方向看屋面的投影轮廓（Polygon，坐标含 sign 镜像与标高）。"""
    x0, y0, x1, y1 = roof['bounds']
    eave, ridge = roof['eave'], roof['ridge']
    if roof['type']=='twin':
        return unary_union([roof_elevation(p,axis,sign) for p in roof['parts']])
    if roof['type'] == 'hip':
        projected = [Polygon([(sign * p[axis], p[2]) for p in face]) for face in roof['faces']]
        return unary_union([polygon.buffer(0) for polygon in projected if polygon.area > 1e-8])
    if roof['axis'] == axis:
        # 与屋脊平行看过去：檐口到屋脊的整幅矩形（山墙立挺）
        lo, hi = (y0, y1) if axis == 1 else (x0, x1)
        return Polygon([(sign * lo, eave), (sign * hi, eave),
                        (sign * hi, ridge), (sign * lo, ridge)])
    # 垂直看过去：山墙三角形
    c = (x0 + x1) / 2 if axis == 0 else (y0 + y1) / 2
    lo, hi = (x0, x1) if axis == 0 else (y0, y1)
    return Polygon([(sign * lo, eave), (sign * c, ridge), (sign * hi, eave)])


from site_layout import pieces  # noqa: E402  (供 hip 剖面使用，延迟导入避免环)

TERRACE_HEIGHT = 1.20


def roof_policy(cover, eave, limit, entrance, project=None):
    """Project preference: rise / full span, measured to the roof surface.
    Hip span = twice the maximum skeleton run. Never raise the stated limit.
    """
    from arch_style import style_key
    project=project or {}
    form=project.get('roof_form')
    profile=project.get('_regional') or {}
    style=profile.get('key') or style_key(project.get('style'))
    if form=='flat':
        return dict(kind='flat',ridge_m=None,note='平屋顶 · 排水及防水待深化')
    auto=limit is None and (form=='pitched' or ((form=='auto' or project.get('style')) and style!='modern'))
    cap=project.get('_roof_cap_m',120)
    if auto:
        limit=cap
    elif limit is not None:
        limit=min(limit,cap)
    if limit is None or (limit<=eave+.01 and not (auto or form=='pitched' or (form=='auto' and style!='modern'))):
        return dict(kind='flat', ridge_m=None, note='未指定坡屋面高差，按平屋面预览')
    from shapely.errors import GEOSException
    conflict = dict(kind='pending', ridge_m=None, limit_m=limit)
    if cover.geom_type != 'Polygon' or cover.is_empty or not cover.is_valid:
        return dict(conflict, issue='退台后屋面不连续，请调整顶层布局')
    x,y,u,v=cover.bounds
    preferred = 0 if entrance in ('south','north') else 1 if entrance in ('east','west') else int(v-y>u-x)
    if style in ('xinzhongshi','suzhou') and form in ('auto','pitched'):
        preferred=1-preferred  # main gable toward the entrance
    if cover.equals(box(x,y,u,v)):
        spans = (v-y,u-x)
        axis = preferred if spans[preferred]/5 <= limit-eave+1e-8 else spans.index(min(spans))
        span = spans[axis]
        kind='gable'
        if profile and project.get('facade_mode')=='layered':
            if style=='european':
                kind,axis,span='hip',None,min(spans)
            elif style in ('suzhou','xinjie') and '海岛' not in profile['name']:
                candidates=[i for i in (1-preferred,preferred) if spans[i]>=10.2 and
                            spans[i]/10<=limit-eave+1e-8 and spans[1-i]>=4.5]
                if candidates:
                    kind,axis='twin',candidates[0]
                    span=spans[axis]/2
    else:
        try:
            probe = slope_roof(cover,eave,eave+1)
            axis,span,kind = None,2/probe['pitch'],'hip'
        except (ArithmeticError,GEOSException,IndexError,KeyError,RuntimeError,ValueError):
            return dict(conflict, issue='屋脊交线或覆盖校核失败，请简化顶层折角')
    if span/5 > limit-eave+1e-8:
        return dict(conflict, span_m=span, min_ridge_m=eave+span/5, max_eave_m=limit-span/5,
                    issue=f'坡屋面有效全跨 {span:.2f} m，按 1∶5 屋脊至少需 {eave+span/5:.3f} m，超过控制高度 {limit:g} m。'
                          '可缩小顶层，或在层高允许时降低檐口')
    reserve={'huizhou':.58,'minnan':.50}.get(style,.09)
    # Keep a feasible explicit ridge. Reserve headroom for decorative ends
    # only where requested or where an auto-sized ridge has room.
    trim=min(max(0.,limit-eave-span/(5 if auto or style in ('huizhou','minnan') else 3)),reserve)
    rise=min(limit-eave-trim,span/(4 if auto else 3))
    note=({'gable':'双坡','hip':'等坡多坡','twin':'双联坡顶（中沟排水待专项复核）'}[kind])+f' · 高跨比 1∶{span/rise:.2f} · 全跨 {span:.2f} m · 屋脊 {eave+rise:.3f} m'
    if auto:
        note+='（按实际全跨试排）'
    elif eave+rise < limit-1e-7:
        note += f'（控制高度 {limit:g} m，含脊饰预留）'
    if trim<reserve-.001:
        note+=' · 限高收紧，缩减或取消脊饰'
    source='按全跨试排' if auto else ('按比例试排' if eave+rise<limit-1e-7 else '录入')
    return dict(kind=kind,axis=axis,span_m=span,rise_m=rise,ridge_m=eave+rise,limit_m=limit,
                ridge_source=source,note=note,trim_m=round(trim,6))

