"""Project-level courtyard wall form, height and local rule defaults."""
from __future__ import annotations

import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent / 'data'
RULE_PATH = ROOT / '03_规则库' / '新街街道_v1.json'

FORM_LABELS = {'wall': '白墙（实墙）', 'fence': '通透式围栏'}
MIN_HEIGHT = 0.6
MAX_HEIGHT = 2.6
LEGACY_DEFAULT = {'form': 'wall', 'height_m': 1.75}
PROVINCIAL_GUIDELINE = {
    'label': '《浙江省农村住房设计导则（试行）》5.2.37',
    'clause': '5.2.37',
    'note': '围墙形式应采用通透式围墙，或者采用绿植形成生态化围墙，不应采用非通透的封闭式围墙；围墙高度不宜大于2 m。',
    'source': 'https://zjjcmspublic.oss-cn-hangzhou-zwynet-d01-a.internet.cloud.zj.gov.cn/jcms_files/jcms1/web3197/site/attach/0/6bb82941232d4256bb10501160a965ff.pdf',
}


def _load_rules():
    try:
        return json.loads(RULE_PATH.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}


_RULES = _load_rules()
_LOCAL_RULE = _RULES.get('courtyard_wall') or {
    'form': 'fence',
    'max_height_m': 0.9,
    'clause': '2025年实施细则附件7《新街街道农民建房告知单》',
    'note': '确需建设围墙的，需建设通透式围墙，高度控制在0.9米以下；不得占用农用地建设庭院围墙。',
    'source': 'https://zjjcmspublicnew.oss-cn-hangzhou-zwynet-d01-a.internet.cloud.zj.gov.cn/cms_files/jcms1/web2243/site/attach/0/ac04425de5cd4f23b57a7d7d1c43d5d2.docx?fileName=ac04425de5cd4f23b57a7d7d1c43d5d2.docx',
}


def local_rule():
    return dict(_LOCAL_RULE)


def _location(project):
    """Match the same canonical region logic used by the rule engine."""
    try:
        from admin_divisions import address_context
        from site_catalog import project_location
        return tuple(project_location(project, address_context(project)))
    except Exception:
        values = [str(project.get(key) or '').strip() for key in ('province', 'city', 'district', 'town')]
        if all(values):
            return tuple(values)
        address = re.sub(r'\s+', '', str(project.get('address') or ''))
        match = re.match(r'^(?:浙江省?)?(?:杭州市?)?(萧山区)(新街街道)', address)
        if match:
            return '浙江省', '杭州市', *match.groups()
        return tuple(values)


def is_xinjie(project):
    location = _location(project)
    canonical = [str(item or '').removesuffix(suffix) for item, suffix in
                 zip(location, ('省', '市', '区', '街道'))] if len(location) == 4 else []
    return canonical == ['浙江', '杭州', '萧山', '新街']


def defaults(project):
    if is_xinjie(project):
        return {'form': _LOCAL_RULE.get('form', 'fence'),
                'height_m': float(_LOCAL_RULE.get('max_height_m', 0.9))}
    return dict(LEGACY_DEFAULT)


def normalize(project):
    project = project if isinstance(project, dict) else {}
    local = is_xinjie(project)
    base = ({'form': _LOCAL_RULE.get('form', 'fence'),
             'height_m': float(_LOCAL_RULE.get('max_height_m', 0.9))} if local
            else dict(LEGACY_DEFAULT))
    raw_form = str(project.get('courtyard_wall_form') or '').strip().lower()
    form = raw_form if raw_form in FORM_LABELS else base['form']
    raw_height = project.get('courtyard_wall_height_m')
    try:
        parsed_height = float(raw_height) if raw_height not in (None, '') and not isinstance(raw_height, bool) else None
    except (TypeError, ValueError):
        parsed_height = None
    height = parsed_height if parsed_height is not None else base['height_m']
    height = min(MAX_HEIGHT, max(MIN_HEIGHT, height))
    warnings = []
    if local:
        max_height = float(_LOCAL_RULE.get('max_height_m', 0.9))
        if form != _LOCAL_RULE.get('form', 'fence'):
            warnings.append('白墙（实墙）不符合告知单要求的通透式围墙')
        if height > max_height + 1e-9:
            warnings.append(f"院墙高度 {height:.2f} m 超过告知单 {max_height:g} m 的控制要求")
        compliant = form == _LOCAL_RULE.get('form', 'fence') and height <= max_height + 1e-9
        rule = {**dict(_LOCAL_RULE), 'label': '新街街道2025年实施细则附件7《新街街道农民建房告知单》',
                'max_height_m': max_height, 'form_required': _LOCAL_RULE.get('form', 'fence')}
    else:
        if form == 'wall':
            warnings.append('白墙（实墙）与浙江省导则“不应采用非通透的封闭式围墙”的参考要求不一致')
        if height > 2.0 + 1e-9:
            warnings.append('院墙高度超过浙江省导则建议的 2.0 m')
        compliant = form == 'fence' and height <= 2.0 + 1e-9
        rule = dict(PROVINCIAL_GUIDELINE)
    return {
        'form': form,
        'form_label': FORM_LABELS[form],
        'height_m': round(height, 3),
        'label': f'{FORM_LABELS[form]} {height:.2f} m',
        'source': 'project' if raw_form in FORM_LABELS or parsed_height is not None else 'default',
        'explicit': raw_form in FORM_LABELS or parsed_height is not None,
        'is_xinjie': local,
        'compliant': compliant,
        'warnings': warnings,
        'rule': rule,
        'defaults': base,
        'guideline': dict(PROVINCIAL_GUIDELINE),
    }


def summary_fields(project, info=None):
    info = info or normalize(project)
    return {
        'courtyard_wall_form': info['form'],
        'courtyard_wall_height_m': info['height_m'],
        'courtyard_wall_form_label': info['form_label'],
        'courtyard_wall_label': info['form_label'],
        'courtyard_wall_compliant': info['compliant'],
        'courtyard_wall_is_xinjie': info['is_xinjie'],
        'courtyard_wall_warning': '；'.join(info['warnings']),
        'courtyard_wall_rule': info['rule'].get('label') or info['rule'].get('clause') or '',
    }


def rule_row(project, info=None):
    info = info or normalize(project)
    local = info['is_xinjie']
    if local:
        basis = f"{_LOCAL_RULE.get('clause', '')}：{_LOCAL_RULE.get('note', '')}"
        url = _LOCAL_RULE.get('source', '')
        title = '院墙形式与高度（新街告知单）'
        if info['compliant']:
            value = f"{info['label']}（通透式、≤{float(_LOCAL_RULE.get('max_height_m', 0.9)):g} m）"
        else:
            value = f"{info['label']}；告知单要求 {FORM_LABELS.get(_LOCAL_RULE.get('form', 'fence'), '通透式围栏')}、≤{float(_LOCAL_RULE.get('max_height_m', 0.9)):g} m"
    else:
        basis = f"{PROVINCIAL_GUIDELINE['label']}：{PROVINCIAL_GUIDELINE['note']}"
        url = PROVINCIAL_GUIDELINE['source']
        title = '院墙形式与高度（省导则参考）'
        value = info['label'] + ('；超过 2 m 建议限值' if info['height_m'] > 2.0 + 1e-9 else '')
    return {
        'label': title,
        'status': 'pass' if info['compliant'] else 'needs_review',
        'value': value,
        'basis': basis,
        'url': url,
        'warnings': list(info['warnings']),
    }
