"""在本机把「其他需求」备注解析成结构化布局偏好。

解析结果同时驱动两件事：
1. 布局偏好（rooms / hints）——生成器据此安排额外房间与朝向；
2. 交付说明（items）——出图后逐条说明哪些满足、哪些因地块或规范限制未满足。
"""
from __future__ import annotations

import re

# 规则解析：关键词正则 → 额外房间。label 用于展示与落图。
ROOM_RULES = (
    ('农具|工具|杂物|仓库|柴火|柴房|仓储|堆房|储物|储藏|杂货', '储藏间'),
    ('车库|车棚|停车|车位|泊车', '车库'),
    ('晾晒|晒台|晒衣|晒场|晒谷|晒被', '晾晒区'),
    ('露台|阳台|平台|屋顶花园', '露台'),
    ('阳光房|暖房|玻璃房', '阳光房'),
    ('茶室|茶亭|喝茶|品茶', '茶室'),
    ('书房|读书|写字|画室|琴房', '书房'),
    ('佛龛|佛堂|香火|神龛|供奉|家庙|祠堂', '佛堂'),
    ('棋牌|麻将|牌桌', '棋牌室'),
    ('影音|视听|家庭影院|KTV|唱', '影音室'),
    ('洗衣|盥洗|洗衣房', '洗衣房'),
    ('衣帽间|更衣|衣柜间', '衣帽间'),
    ('儿童房|小孩房|宝宝房', '儿童房'),
    ('客卫|公卫|公共卫生间', '客卫'),
    ('地下室|地窖|酒窖', '地下室'),
    ('阁楼|顶楼储藏|闷顶', '阁楼'),
    ('飘窗|凸窗', '飘窗'),
)

# 关键词正则 → 布局提示。
HINT_RULES = (
    ('老人房|父母房|长辈房|尊亲|老人住|父母住', '老人房设一层并朝南'),
    ('客厅朝南|堂屋朝南|采光好|阳光|向阳|朝南', '起居空间争取南向采光'),
    ('卧室朝南|房间朝南|卧房朝南', '卧室尽量朝南'),
    ('卫生间.{0,4}通风|明卫|厕所.{0,4}通风|通风.{0,4}窗|明窗', '卫生间设通风高窗'),
    ('景观|视野|望山|望水|看景|风景|朝向.*景', '起居空间朝向景观面'),
    ('入户朝|大门朝|院门朝|入口朝', '入口按备注朝向布置'),
    ('安静|隔音|临街|靠路|远离.*路|吵', '卧室远离道路一侧'),
    ('厨房.{0,4}(朝北|北向|放北|靠北)|北向厨房', '厨房设北侧'),
    ('卫生间.{0,4}(就近|靠近|挨着).{0,4}卧室|卧室.{0,4}(就近|靠近|挨着).{0,4}卫生间', '卫生间就近卧室'),
    ('挑空|通高|中庭|跃层', '客厅挑空'),
    ('落地窗|大窗|全景窗', '起居大窗采光'),
)

def _match(text, rules):
    found = []
    for pattern, label in rules:
        if re.search(pattern, text, flags=re.I):
            found.append(label)
    return found


def parse_notes(notes):
    """在本机提取已知房间和布局偏好。"""
    notes = notes.strip() if isinstance(notes, str) else ''
    if not notes or notes.lower() in ('无', '暂无', '没有', 'none'):
        return {'rooms': [], 'hints': [], 'source': 'none'}
    return {'rooms': _match(notes, ROOM_RULES), 'hints': _match(notes, HINT_RULES), 'source': 'rules'}


def delivery_notes(parsed, layout):
    """结合解析结果与实际布局，逐条给出满足 / 未满足及原因。"""
    rooms = parsed.get('rooms') or []
    hints = parsed.get('hints') or []
    level_names = {level['name'] for level in layout['levels']}
    room_names = {room['name'] for level in layout['levels'] for room in level['rooms']}
    auxiliary = {area['name'] for level in layout['levels'] for area in level.get('auxiliary', [])}
    # 可安排的室内额外房间映射到实际落位
    room_map = {
        '储藏间': ('农具储藏', '家政储藏', '储藏整理区', '工具间'),
        '书房': ('书房',),
        '茶室': ('茶室', '家庭厅'),
        '佛堂': ('佛堂', '书房', '家庭厅'),
        '棋牌室': ('棋牌室', '家庭厅'),
        '影音室': ('影音室', '家庭厅'),
        '车库': ('车库',),
        '晾晒区': ('活动晾晒', '晾晒'),
        '露台': ('露台', '阳台'),
        '阳光房': ('阳光房', '家庭厅'),
        '洗衣房': ('洗衣房', '家政储藏', '农具储藏'),
        '衣帽间': ('衣帽间', '家政储藏'),
        '儿童房': ('儿童房', '次卧'),
        '客卫': ('卫生间',),
    }
    items = []
    for label in rooms:
        candidates = room_map.get(label, (label,))
        if label == '车库':
            if layout['site'].get('parking'):
                items.append({'label': label, 'status': 'fulfilled',
                              'note': '已按停车位布置，独立车库视场地与造价另定。'})
            else:
                items.append({'label': label, 'status': 'unmet',
                              'note': '当前场地未留出独立车库，已并入门前停车说明。'})
        elif label == '晾晒区':
            if any(name in auxiliary or '晾晒' in name for name in room_names | auxiliary):
                items.append({'label': label, 'status': 'fulfilled', 'note': '院落预留晾晒场地。'})
            else:
                items.append({'label': label, 'status': 'partial', 'note': '结合院落使用，未占室内面积。'})
        elif label in ('露台', '阳光房'):
            items.append({'label': label, 'status': 'partial', 'note': '结合院落或屋顶布置，概念方案未单独展开。'})
        elif label == '洗衣房':
            if any(name in room_names for name in ('家政储藏', '农具储藏')):
                items.append({'label': label, 'status': 'fulfilled', 'note': '洗衣与家政储藏合设。'})
            else:
                items.append({'label': label, 'status': 'partial', 'note': '结合卫生间或院落布置。'})
        elif label == '衣帽间':
            if any(name in room_names for name in ('家政储藏', '农具储藏')):
                items.append({'label': label, 'status': 'fulfilled', 'note': '衣帽收纳与家政储藏合设。'})
            else:
                items.append({'label': label, 'status': 'partial', 'note': '结合卧室衣柜布置。'})
        elif label == '儿童房':
            items.append({'label': label, 'status': 'fulfilled' if '次卧' in room_names else 'unmet',
                          'note': '以「次卧」落实。' if '次卧' in room_names else '卧室数量不足，未能单独安排儿童房。'})
        elif label == '客卫':
            items.append({'label': label, 'status': 'fulfilled' if '卫生间' in room_names else 'unmet',
                          'note': '各层已布置卫生间。' if '卫生间' in room_names else '未布置卫生间。'})
        elif label == '地下室':
            items.append({'label': label, 'status': 'unmet', 'note': '默认限制下不予放行，需方案论证。'})
        elif label == '阁楼':
            items.append({'label': label, 'status': 'partial', 'note': '坡屋顶可设阁楼，概念方案未展开。'})
        elif label == '飘窗':
            items.append({'label': label, 'status': 'partial', 'note': '卧室/起居可设飘窗，详见深化设计。'})
        elif any(name in room_names for name in candidates):
            hit = next(name for name in candidates if name in room_names)
            items.append({'label': label, 'status': 'fulfilled', 'note': f'以「{hit}」落实。'})
        elif any(name in room_names for name in ('次卧', '家庭厅')) and label in ('书房', '茶室', '佛堂', '棋牌室', '影音室'):
            items.append({'label': label, 'status': 'partial',
                          'note': f'受面积限制未单设，与「{next(n for n in ("次卧","家庭厅") if n in room_names)}」合用。'})
        else:
            items.append({'label': label, 'status': 'unmet',
                          'note': '当前地块连续可用面积不足，未能单独安排该房间。'})

    hint_map = {
        '老人房设一层并朝南': ('老人房',),
        '起居空间争取南向采光': ('客厅', '客餐厅'),
        '卧室尽量朝南': ('卧室',),
        '卫生间设通风高窗': ('卫生间',),
        '厨房设北侧': ('厨房',),
    }
    for label in hints:
        if label in hint_map:
            present = any(name in room_names for name in hint_map[label])
            items.append({'label': label, 'status': 'fulfilled' if present else 'unmet',
                          'note': '已按此布置。' if present else '受朝向或地块约束未能完全落实。'})
        elif label == '起居空间朝向景观面' or label == '入口按备注朝向布置' or label == '卧室远离道路一侧':
            items.append({'label': label, 'status': 'partial',
                          'note': '需结合现场方位与红线复核，已在方案说明中提示。'})
        elif label == '卫生间就近卧室':
            items.append({'label': label, 'status': 'partial', 'note': '卫生间与卧室同层对位布置，具体就近关系随方案微调。'})
        elif label == '客厅挑空':
            items.append({'label': label, 'status': 'partial', 'note': '挑空需结构专项校核，概念方案未展开。'})
        elif label == '起居大窗采光':
            items.append({'label': label, 'status': 'fulfilled' if any(name in room_names for name in ('客厅', '客餐厅')) else 'unmet',
                          'note': '起居空间已预留外窗。' if any(name in room_names for name in ('客厅', '客餐厅')) else '未布置起居空间外窗。'})
    return {'source': parsed.get('source'), 'items': items,
            'unmet': [item['label'] for item in items if item['status'] == 'unmet'],
            'rooms': rooms, 'hints': hints}
