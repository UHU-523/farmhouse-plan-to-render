"""Plan-to-render service: PDF -> measured scene -> Blender Cycles job."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'vendor'))
sys.path.insert(0, str(ROOT / 'src'))

STYLES = {
    'xinzhongshi': {'label': '新中式 · 浅墙深框', 'wall': '#f0eee8', 'roof': '#33363b'},
    'xinjie': {'label': '江南 · 木构披檐', 'wall': '#f5f0e6', 'roof': '#292b33'},
    'zhedong': {'label': '浙东 · 青砖灰瓦', 'wall': '#737982', 'roof': '#2e333d'},
    'modern': {'label': '现代 · 浅灰真石漆', 'wall': '#d4d9de', 'roof': '#353d47'},
    'minnan': {'label': '闽南式 · 红砖白石燕尾脊', 'wall': '#9c4a38', 'roof': '#994435'},
    'huizhou': {'label': '徽派 · 粉墙黛瓦马头墙', 'wall': '#f2f0eb', 'roof': '#8c949e'},
    'suzhou': {'label': '苏式园林 · 粉墙黛瓦', 'wall': '#f2f0eb', 'roof': '#8f969e'},
    'european': {'label': '欧式 · 石材线脚与拱窗', 'wall': '#e8ded0', 'roof': '#a8b0bd'},
}
STYLE_ORDER = list(STYLES)

VIEWS = {
    'southeast': {'label': '东南主视角', 'azim': 34, 'elev': 27},
    'aerial': {'label': '鸟瞰', 'azim': 40, 'elev': 38},
    'south': {'label': '正南立面', 'azim': 0, 'elev': 6},
    'west': {'label': '西侧人视', 'azim': -90, 'elev': 10},
    'southwest': {'label': '西南鸟瞰', 'azim': -40, 'elev': 26},
}
VIEW_ORDER = list(VIEWS)

QUALITIES = {
    'draft': {'label': '快速', 'width': 960, 'height': 600, 'samples': 32, 'hint': '默认档，先快速看构图'},
    'standard': {'label': '标准', 'width': 1440, 'height': 900, 'samples': 96, 'hint': '推荐出图，接近原始质量，CPU 下可能需数分钟'},
    'high': {'label': '高清', 'width': 1920, 'height': 1200, 'samples': 192, 'hint': '高清细节，耗时更长'},
}
QUALITY_ORDER = list(QUALITIES)


class PlanError(ValueError):
    """User-facing problem with the uploaded plan or render options."""


class BlenderNotFoundError(RuntimeError):
    pass


def configure_blender(blender_exe=None):
    """Point the renderer at a blender.exe before its module is imported."""
    if blender_exe:
        os.environ['BLENDER_EXE'] = str(blender_exe)
    if 'blender_render' in sys.modules:
        import blender_render
        blender_render.BLENDER_EXE = blender_render._find_blender()


def blender_status():
    try:
        import blender_render
    except Exception as error:
        return {'found': False, 'path': None, 'error': f'渲染模块加载失败：{error}'}
    path = blender_render._find_blender()
    found = bool(path) and Path(path).is_file()
    return {
        'found': found,
        'path': str(path) if path else None,
        'error': None if found else '未找到 Blender，请安装 Blender 4.4+ / 5.x，或在 config.json 设置 blender_exe。',
    }


def summarize(parsed, filename=''):
    measured = parsed.get('measured') or {}
    building = (parsed.get('buildings') or [{}])[0] if parsed.get('buildings') else {}
    site = parsed.get('site') or {}
    rooms = parsed.get('room_schedule') or []
    style_key = parsed.get('style_key') or ''
    return {
        'file': filename,
        'floors': parsed.get('floors') or 0,
        'room_count': sum(len(floor) for floor in rooms),
        'site': {'width_m': site.get('w_m'), 'depth_m': site.get('d_m')},
        'building': {'width_m': building.get('w_m'), 'depth_m': building.get('d_m')},
        'ridge_m': parsed.get('ridge_m') or measured.get('ridge'),
        'eave_m': parsed.get('eave_m') or measured.get('eave'),
        'original_style': style_key,
        'original_style_label': STYLES.get(style_key, {}).get('label', style_key or '未知风貌'),
        'can_preview': bool(parsed.get('can_preview')),
        'page_binding': bool(parsed.get('page_binding')),
        'mode': 'measured' if measured.get('exact') else 'legacy',
        'measured_exact': bool(measured.get('exact')),
        'warnings': measured.get('warnings') or [],
    }


def analyze_plan(data, filename=''):
    from pdf_site_parser import parse_pdf

    try:
        parsed = parse_pdf(data)
    except ValueError as error:
        raise PlanError(str(error)) from None
    except Exception:
        raise PlanError('图纸解析失败，请确认是工作台导出的方案图集 PDF。') from None
    return summarize(parsed, filename)


def _default_cam_dist(parsed):
    measured = parsed.get('measured') or {}
    site_span = float(measured.get('site_span') or 0)
    ridge = float(measured.get('ridge') or measured.get('eave') or parsed.get('eave_m') or 0)
    return max(20.0, site_span * 1.82, 2.2 * ridge)


def prepare_scene(data, *, style, view, quality, remove_furniture=False, export_glb=True):
    """Parse and construct the scene dict accepted by blender_render.

    Returns (scene, metadata). Raises PlanError for user-facing problems.
    """
    from pdf_site_parser import StaleSheetError, parse_pdf

    if style not in STYLES:
        raise PlanError('未知的建筑风貌。')
    if view not in VIEWS:
        raise PlanError('未知的渲染视角。')
    if quality not in QUALITIES:
        raise PlanError('未知的渲染档位。')

    try:
        base = parse_pdf(data)
    except ValueError as error:
        raise PlanError(str(error)) from None
    except Exception:
        raise PlanError('图纸解析失败，请确认是工作台导出的方案图集 PDF。') from None
    parsed = base
    style_fallback = None
    if style != base.get('style_key'):
        if base.get('can_preview'):
            try:
                parsed = parse_pdf(data, preview_style=style)
            except StaleSheetError as error:
                style_fallback = f'风貌试看失败，沿用原图几何：{error}'
                parsed = base
            except Exception:
                style_fallback = '风貌试看失败，沿用原图几何并应用所选材质风格。'
                parsed = base
        else:
            style_fallback = '该图纸未绑定完整风貌参数，将沿用原图几何，仅应用所选材质风格。'

    options = QUALITIES[quality]
    camera = VIEWS[view]
    measured = parsed.get('measured') or {}
    if measured.get('exact'):
        model_measured = measured
        if remove_furniture:
            model_measured = dict(measured)
            model_measured['meshes'] = [
                group for group in measured.get('meshes') or [] if group.get('name') != 'Furniture'
            ]
        if not model_measured.get('meshes'):
            raise PlanError('图纸中没有可渲染的建筑几何。')
        cam_dist = camera.get('dist') or _default_cam_dist(parsed)
        scene = {
            'model': {'measured': model_measured, 'style': style},
            'style': style,
            'cam': {'azim': camera['azim'], 'elev': camera['elev'], 'dist': cam_dist},
            'samples': options['samples'],
            'resolution_x': options['width'],
            'resolution_y': options['height'],
            'export_glb': bool(export_glb),
        }
        mode = 'measured'
    else:
        building = (parsed.get('buildings') or [{}])[0] if parsed.get('buildings') else {}
        site = parsed.get('site') or {}
        yard_w = float(site.get('w_m') or 20)
        yard_d = float(site.get('d_m') or 28)
        roof = 'flat_terrace' if parsed.get('roof') == 'flat_terrace' else 'gable'
        cam_dist = camera.get('dist') or max(28.0, yard_d * 1.6)
        scene = {
            'floors': max(1, int(parsed.get('floors') or 2)),
            'floor_h': float(parsed.get('floor_height_m') or 3.0),
            'w': float(building.get('w_m') or 10),
            'd': float(building.get('d_m') or 10),
            'eave_m': parsed.get('eave_m'),
            'ridge_m': parsed.get('ridge_m'),
            'roof': roof,
            'style': style,
            'yard_w': yard_w,
            'yard_d': yard_d,
            'levels': [{'d': level.get('d_m')} for level in parsed.get('levels') or []],
            'cam': {'azim': camera['azim'], 'elev': camera['elev'], 'dist': cam_dist},
            'samples': options['samples'],
            'resolution_x': options['width'],
            'resolution_y': options['height'],
            'export_glb': bool(export_glb),
        }
        mode = 'legacy'

    metadata = {
        'mode': mode,
        'style': style,
        'style_label': STYLES[style]['label'],
        'view': view,
        'view_label': VIEWS[view]['label'],
        'quality': quality,
        'quality_label': options['label'],
        'width': options['width'],
        'height': options['height'],
        'samples': options['samples'],
        'remove_furniture': bool(remove_furniture),
        'export_glb': bool(export_glb),
        'style_fallback': style_fallback,
        'summary': summarize(parsed),
    }
    return scene, metadata


def submit_plan_render(data, *, style, view, quality, remove_furniture=False, export_glb=True,
                       timeout=600, filename=''):
    """Parse the plan and enqueue a Blender job. Returns (job_id, metadata)."""
    blender = blender_status()
    if not blender['found']:
        raise BlenderNotFoundError(blender.get('error') or '未找到 Blender。')
    scene, metadata = prepare_scene(data, style=style, view=view, quality=quality,
                                    remove_furniture=remove_furniture, export_glb=export_glb)
    import blender_render
    job_id = blender_render.submit_render(scene, timeout=timeout)
    metadata['file'] = filename
    return job_id, metadata
