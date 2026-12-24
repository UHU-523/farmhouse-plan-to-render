"""Resolve input within a versioned local tree, preserving skipped administrative levels."""
from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path
import re


LEVELS = ('province', 'city', 'district', 'town')
SNAPSHOT = Path(__file__).resolve().parent / 'assets' / 'administrative' / 'china-2025.json'
MUNICIPALITIES = {'北京市', '天津市', '上海市', '重庆市'}
SUFFIX = r'(?:维吾尔自治区|壮族自治区|回族自治区|特别行政区|自治区|自治州|街道办事处|自治县|街道|地区|省|市|区|县|镇|乡|盟|旗)$'


@lru_cache(maxsize=1)
def load_snapshot():
    try:
        data = json.loads(SNAPSHOT.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None, {}
    by_parent = defaultdict(list)
    for code, name, parent, level in data['entries']:
        by_parent[parent].append({'code': code, 'name': name, 'parent': parent, 'level': level})
    return data['meta'], by_parent


def _choose(options, entered, remaining):
    if entered:
        exact = [option for option in options if entered in (option['name'], option['code'])]
        aliases = [option for option in options if re.sub(SUFFIX, '', option['name']) == entered]
        candidates = exact or aliases
        return candidates[0] if len(candidates) == 1 else None
    matches = [option for option in options if remaining.startswith(option['name'])]
    return max(matches, key=lambda item: len(item['name']), default=None)


def address_context(data):
    meta, children = load_snapshot()
    entered = {key: str(data.get(key) or '').strip()[:48] for key in LEVELS}
    location = entered.copy()
    selected = dict.fromkeys(LEVELS)
    choices = {key: [] for key in LEVELS}
    choices['province'] = children.get(None, [])
    remaining = re.sub(r'^中华人民共和国|\s+', '', str(data.get('address') or ''))[:180]
    parent = None
    virtual = {}
    for level in LEVELS:
        options = choices[level]
        value = entered[level]
        found = _choose(options, value, remaining)
        if not found and not value:
            option = virtual.get(level)
            if option and (len(options) == 1 or
                           _choose([r for r in children[parent] if r['level'] == 'district'],
                                   entered['district'], remaining)):
                found = option
        if not found:
            break
        name = found['name']
        if remaining.startswith(name):
            remaining = remaining[len(name):]
        elif found.get('display_only') and name in MUNICIPALITIES:
            remaining = remaining.removeprefix('市辖区')
        elif not found.get('display_only'):
            remaining = remaining[len(value):] if value and remaining.startswith(value) else ''
        location[level] = name
        if not found.get('display_only'):
            selected[level] = found
            parent = found['code']

        below = children.get(parent, [])
        if level == 'province':
            choices['city'] = [r for r in below if r['level'] == 'city']
            if any(r['level'] == 'district' for r in below):
                label = name if name in MUNICIPALITIES else '省级直辖'
                virtual['city'] = {'name': label, 'code': None, 'display_only': True}
                choices['city'] = [*choices['city'], virtual['city']]
        elif level == 'city':
            choices['district'] = [r for r in below if r['level'] == 'district']
            if not choices['district'] and any(r['level'] == 'town' for r in below):
                virtual['district'] = {'name': name, 'code': None, 'display_only': True}
                choices['district'] = [virtual['district']]
        elif level == 'district':
            choices['town'] = [r for r in below if r['level'] == 'town']

    if not meta:
        status = 'unavailable'
    elif selected['town']:
        status = 'matched'
    elif any(entered[key] and not selected[key] and location[key] != virtual.get(key, {}).get('name')
             for key in LEVELS):
        status = 'manual'
    elif parent and not children.get(parent):
        status = 'coverage_gap'
    else:
        status = 'incomplete'
    return {'location': location, 'selected': selected, 'choices': choices, 'status': status,
            'as_of': meta['as_of'] if meta else None, 'source': meta['source'] if meta else None,
            'primary': meta['primary'] if meta else None,
            'supplement': meta['supplement'] if meta else None}
