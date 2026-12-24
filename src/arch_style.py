"""Case- and guideline-driven architectural style presets for the farmhouse workbench.

The presets are deliberately rule-based (style features, palettes and proportion notes), not a
generative model: real cases and provincial/rural design guidelines were transcribed into a small
checklist, then the 2D/3D generators were iterated until each style met its checklist.

Style keys are the contract between Python (design/PDF metadata), Three.js and Blender.
"""
from __future__ import annotations

STYLE_DEFINITIONS = {
    'minnan': {
        'label': '闽南式 · 红砖白石燕尾脊',
        'aliases': ('闽南', '红砖厝', '红砖', '燕尾脊', '燕尾', '泉州', '晋江', '厦门', '漳州', '梧林', '蔡氏'),
        'description': '红砖墙、条石勒脚与白石窗套，红瓦坡屋顶；规则矩形顶层为双坡并设燕尾脊，异形顶层按等坡多坡并以脊端起翘/马背式表达；坡屋顶控制在约26–35°。',
        'short': '红砖墙、白石勒脚与窗套、红瓦坡屋顶、燕尾脊/马背脊',
        'features': ('swallowtail_ridge', 'red_brick_wall', 'stone_plinth'),
        'geometry': ('Swallowtail',),
        'window': None,
        'palette': {
            'wall': 0x9c4a38, 'plinth': 0xcfc6b4, 'roof': 0x8e3a2f, 'trim': 0xefe7d9,
            'wood': 0x5a2f22, 'court': 0xa24b3b, 'paving': 0xb8ae9d, 'stone': 0xe7dfd0, 'pbr': 'bricks',
        },
        'guidance': '晋江市建筑风貌导则（2021）：砖红色系墙体、条石/毛石勒脚、砖红色屋面；屋顶分燕尾式与马背式，参考样式取自闽南红砖大厝。',
        'cases': ('泉州蔡氏古民居', '晋江梧林传统村落'),
        'sources': ('http://www.jinjiang.gov.cn/xxgk/flfg/bjgfwj/202111/P020211125620833775829.pdf',
                    'http://wwj.wlt.fj.gov.cn/xwzx/wbyw/202506/t20250610_6923440.htm',
                    'https://jtyst.fj.gov.cn/zwgk/jtyw/mtsy/202502/t20250218_6765589.htm'),
    },
    'huizhou': {
        'label': '徽派 · 粉墙黛瓦马头墙',
        'aliases': ('徽派', '徽州', '马头墙', '粉墙黛瓦', '西递', '宏村', '皖南', '安徽'),
        'description': '粉墙黛瓦、青砖/白灰马头墙（阶梯形）、高墙深院；马头墙高出屋面并作阶梯跌落、封檐压顶；规则矩形顶层为双坡，异形顶层按端部阶梯封火墙表达。',
        'short': '粉墙黛瓦、阶梯马头墙高出屋面、青砖/白灰压顶',
        'features': ('matou_wall', 'white_wall', 'dark_tile'),
        'geometry': ('Matou', 'MatouCap'),
        'window': None,
        'palette': {
            'wall': 0xf2f0e9, 'plinth': 0x5d6166, 'roof': 0x2d3237, 'trim': 0x2e3237,
            'wood': 0x4a3124, 'court': 0xf1efe8, 'paving': 0x9da1a4, 'stone': 0xcfcbc2, 'pbr': 'plaster',
        },
        'guidance': '安徽省自然资源厅《徽派建筑风貌指引》：粉墙黛瓦，马头墙墙头采用阶梯形/弧形传统形制，材质青砖或白灰；皖南古村落—西递、宏村（UNESCO）以马头墙、三雕与粉墙黛瓦著称。',
        'cases': ('西递、宏村（世界文化遗产）', '徽州古民居马头墙'),
        'sources': ('https://zrzyt.ah.gov.cn/group6/M00/0D/71/wKg8BmgcUWWAJ62xAAt3aVFs0lA593.pdf',
                    'https://zrzyt.ah.gov.cn/group6/M00/0E/FF/wKg8BmmnlNuAPeMrAAxkBPaFHxk742.pdf',
                    'https://whc.unesco.org/en/list/1002/'),
    },
    'suzhou': {
        'label': '苏式园林 · 粉墙黛瓦',
        'aliases': ('苏式', '苏派', '苏州', '园林', '园林式', '江南园林', '吴门', '新苏式'),
        'description': '粉墙黛瓦、深色木构与格栅窗、白墙月洞门、漏窗、湖石；轻盈体量、借景框景的园林式布局；规则矩形顶层为双坡，异形顶层按等坡多坡。',
        'short': '粉墙黛瓦、木格栅窗、月洞门与漏窗、湖石',
        'features': ('lattice_window', 'moon_gate', 'leaky_window', 'rockery'),
        'geometry': ('Lattice', 'MoonGate', 'MoongateWall', 'LeakyWindow', 'Rockery'),
        'window': {'lattice': True},
        'palette': {
            'wall': 0xf3f2ec, 'plinth': 0x5f6468, 'roof': 0x30363a, 'trim': 0x3c4144,
            'wood': 0x5a3a29, 'court': 0xf1f0ea, 'paving': 0x9ea2a2, 'stone': 0xbfc0ba, 'pbr': 'plaster',
        },
        'guidance': '《苏州市农房设计方案汇编》（江苏省住建厅，2022）：采用粉墙黛瓦、镂空花窗及双坡屋顶等元素；苏州经典园林（UNESCO）以粉墙、黛瓦、漏窗、月洞门和湖石营造框景。',
        'cases': ('苏州市农房设计方案汇编', '拙政园/留园/网师园'),
        'sources': ('http://www.c-dwellings.com/images/article/files/20241216_16104122494.pdf',
                    'https://whc.unesco.org/en/list/813/',
                    'https://baike.baidu.com/item/%E8%8B%8F%E6%B4%BE%E5%BB%BA%E7%AD%91/23222583'),
    },
    'european': {
        'label': '欧式 · 石材线脚与拱窗',
        'aliases': ('欧式', '欧陆', '欧洲', '欧式别墅', '法式', '英式', '古典欧', '罗马柱', '拱窗'),
        'description': '米黄/石材色墙体、深灰坡屋顶，石质拱形窗套、墙角隅石、分层檐口线脚；对称三段式立面，附属门廊柱式。',
        'short': '米黄/石材色墙体、深灰坡顶、拱形窗套、隅石与檐口线脚',
        'features': ('arched_window', 'quoins', 'cornice'),
        'geometry': ('Arch', 'Quoin', 'Cornice'),
        'window': {'arch': True},
        'palette': {
            'wall': 0xe8dfcf, 'plinth': 0x8c877c, 'roof': 0x4a525a, 'trim': 0xd7cbb7,
            'wood': 0x5a3a28, 'court': 0xe5dccb, 'paving': 0xb1aa9c, 'stone': 0xd9cfbd, 'pbr': 'plaster',
        },
        'guidance': '真实欧式住宅案例常见要素：米黄/石材墙面、深灰或陶红坡屋顶、圆拱窗与石券、隅石/勒脚、檐口线脚；坡屋顶仍按26–35°控制，需按属地风貌导则审查（部分农房导则不鼓励欧式）。',
        'cases': ('浙江杭州欧式自建别墅（米黄外墙+深灰坡屋顶+拱形窗）', '三层农村欧式自建房（石材+拱窗+坡屋顶）'),
        'sources': ('https://www.2003n.com/hd/a700.html',
                    'https://www.zhulouren.com/n290070.html',
                    'https://npgallery.nps.gov/NRHP/GetAsset/NRHP/88001636_text',
                    'http://zjj.suqian.gov.cn/szjj/tzgg/202511/216f30fa049b46978d0bc95bfad71747/files/8c019336a72a44f294f1a1c6cd48d239.pdf'),
    },
    'xinzhongshi': {
        'label': '新中式 · 浅墙深框',
        'aliases': ('新中式', '新东方', '中式', '禅意', '禅', '东方'),
        'description': '浅色墙面、深色框樘与檐口，现代体量与中式细部结合。',
        'short': '浅墙深框、现代体量、中式细部',
        'features': ('neo_eave', 'timber_screen'),
        'geometry': ('NeoEave', 'TimberScreen'),
        'palette': {
            'wall': 0xf2efe8, 'plinth': 0x4a4d51, 'roof': 0x33373d, 'trim': 0x2c2f33,
            'wood': 0x4a3a2b, 'court': 0xefece5, 'paving': 0xb3aea3, 'stone': 0xcec6ba, 'pbr': 'plaster',
        },
    },
    'xinjie': {
        'label': '浙派民居 · 粉墙黛瓦',
        'aliases': ('浙南', '海岛石厝', '浙派', '新街', '江南', '传统', '白墙', '黛瓦'),
        'description': '粉墙黛瓦、坡屋顶与院落，江南/浙派传统民居基调。',
        'short': '粉墙黛瓦、坡屋顶、院落',
        'features': ('white_wall', 'grey_tile'),
        'geometry': (),
        'palette': {
            'wall': 0xf4f2ec, 'plinth': 0x5f6773, 'roof': 0x262d36, 'trim': 0x33373d,
            'wood': 0x4a3a2b, 'court': 0xf0ede6, 'paving': 0x9aa3ad, 'stone': 0xcec6ba, 'pbr': 'plaster',
        },
    },
    'zhedong': {
        'label': '浙东民居 · 青砖灰瓦',
        'aliases': ('浙东', '青砖'),
        'description': '青砖灰瓦、石基与坡屋顶。',
        'short': '青砖灰瓦、石基、坡屋顶',
        'features': ('brick_wall',),
        'geometry': (),
        'palette': {
            'wall': 0x737982, 'plinth': 0x454d59, 'roof': 0x2e343d, 'trim': 0x3a3d43,
            'wood': 0x4a3a2b, 'court': 0x7c828c, 'paving': 0x868d96, 'stone': 0xcec6ba, 'pbr': 'bricks',
        },
    },
    'modern': {
        'label': '现代新农居 · 浅灰真石漆',
        'aliases': ('现代', '真石漆', '极简', '简约'),
        'description': '浅灰真石漆、简洁体块与现代窗型。',
        'short': '浅灰真石漆、简洁体块、现代窗型',
        'features': ('modern_wall',),
        'geometry': (),
        'palette': {
            'wall': 0xd4d9df, 'plinth': 0x3f4c5e, 'roof': 0x363e48, 'trim': 0x2b3544,
            'wood': 0x4a3a2b, 'court': 0xcbd1d8, 'paving': 0x9ba3ac, 'stone': 0xcec6ba, 'pbr': 'plaster',
        },
    },
}

STYLE_KEYS = tuple(STYLE_DEFINITIONS)
DEFAULT_STYLE = 'xinzhongshi'
# Order matters: explicit heritage/style words first, generic words last.
_ORDER = ('minnan', 'huizhou', 'suzhou', 'european', 'zhedong', 'xinzhongshi', 'modern', 'xinjie')


def style_key(text, default=DEFAULT_STYLE):
    """Map a free-text workbench style to the internal style key."""
    value = str(text or '')
    if value in STYLE_DEFINITIONS:
        return value
    # Generic wall finishes should not override an explicit courtyard style.
    for key in _ORDER:
        if any(alias in value and alias != '粉墙黛瓦' for alias in STYLE_DEFINITIONS[key]['aliases']):
            return key
    return default


def style_info(text):
    """Return a copy of the style definition plus its resolved key."""
    key = style_key(text)
    info = dict(STYLE_DEFINITIONS[key])
    info['key'] = key
    return info


def feature_summary(text):
    info = style_info(text)
    cases = '、'.join(info.get('cases') or ())
    text = info.get('description') or ''
    if cases:
        text += f'（案例参照：{cases}）'
    return text


# Case/guideline driven checklists used by check-style.py and documentation.
STYLE_BENCHMARKS = {
    'minnan': {'features': ('Swallowtail',), 'dxf_text': '闽南'},
    'huizhou': {'features': ('Matou', 'MatouCap'), 'dxf_text': '徽派'},
    'suzhou': {'features': ('Lattice', 'MoonGate', 'LeakyWindow', 'Rockery'), 'dxf_text': '苏式'},
    'european': {'features': ('Arch', 'Quoin', 'Cornice'), 'dxf_text': '欧式'},
}
