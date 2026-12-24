from csv import DictReader
from datetime import date
from pathlib import Path
import json
import re
import sys

from admin_divisions import LEVELS, address_context
from daylight_core import solar_position


ROOT = Path(__file__).resolve().parent.parent / 'data'
LIBRARY = ROOT / '01_规范法规与数据'
try:
    SOURCE_INDEX = {record['id']: record for record in json.loads((LIBRARY / '来源索引.json').read_text(encoding='utf-8-sig'))}
except (FileNotFoundError, OSError, ValueError):
    SOURCE_INDEX = {}
REGIONAL_DATA = ROOT / '02_地块与现场' / '地形气象与周边' / '首版_区域参考'
REGIONAL_CASES = LIBRARY / '06_案例与文献' / '全国在地农房案例索引.json'
REGIONAL_CATALOG = LIBRARY / '按区划编码的属地资料.json'
REGIONAL_CLIMATE = REGIONAL_DATA / '按区划_NASA_POWER_2022-2024.json'
PILOT = ('浙江省', '杭州市', '萧山区', '新街街道')
REGION_KEYS = LEVELS

# 区划中心近似经纬度（宗地级精度仍需实测；供无区域样点的地区自动代入日照参考点）
ADMIN_POINTS = {
    # 省级（省会/政府驻地近似）
    '北京市': (39.9042, 116.4074), '天津市': (39.0851, 117.1994), '河北省': (38.0428, 114.5149),
    '山西省': (37.8706, 112.5489), '内蒙古自治区': (40.8426, 111.7499), '辽宁省': (41.8357, 123.4291),
    '吉林省': (43.8171, 125.3235), '黑龙江省': (45.8038, 126.5350), '上海市': (31.2304, 121.4737),
    '江苏省': (32.0603, 118.7969), '浙江省': (30.2741, 120.1551), '安徽省': (31.8612, 117.2849),
    '福建省': (26.0743, 119.2965), '江西省': (28.6820, 115.8579), '山东省': (36.6758, 117.0049),
    '河南省': (34.7466, 113.6254), '湖北省': (30.5465, 114.3419), '湖南省': (28.2282, 112.9388),
    '广东省': (23.1291, 113.2644), '广西壮族自治区': (22.8170, 108.3665), '海南省': (20.0440, 110.1999),
    '重庆市': (29.5630, 106.5516), '四川省': (30.6509, 104.0757), '贵州省': (26.6470, 106.6302),
    '云南省': (25.0453, 102.7097), '西藏自治区': (29.6470, 91.1176), '陕西省': (34.2658, 108.9541),
    '甘肃省': (36.0611, 103.8343), '青海省': (36.6171, 101.7782), '宁夏回族自治区': (38.4712, 106.2587),
    '新疆维吾尔自治区': (43.8256, 87.6168), '台湾省': (25.0330, 121.5654),
    '香港特别行政区': (22.3193, 114.1694), '澳门特别行政区': (22.1987, 113.5439),
    # 浙江省地市
    '宁波市': (29.8683, 121.5440), '温州市': (27.9938, 120.6994), '嘉兴市': (30.7460, 120.7556),
    '湖州市': (30.8944, 120.0868), '绍兴市': (30.0303, 120.5802), '金华市': (29.0781, 119.6474),
    '衢州市': (28.9359, 118.8742), '舟山市': (29.9853, 122.2073), '台州市': (28.6564, 121.4208),
    '丽水市': (28.4501, 119.9230),
    # 萧山区（试点区，含下辖主要镇街）
    '萧山区': (30.1838, 120.2643),
    '城厢街道': (30.1784, 120.2746), '北干街道': (30.1820, 120.2630), '蜀山街道': (30.1571, 120.2567),
    '新塘街道': (30.1650, 120.2910), '新街街道': (30.2034, 120.3062), '宁围街道': (30.2110, 120.2940),
    '靖江街道': (30.2340, 120.4320), '南阳街道': (30.2650, 120.4500), '闻堰街道': (30.1350, 120.1760),
    '临浦镇': (29.9500, 120.2260), '义桥镇': (29.9350, 120.1850), '戴村镇': (29.8700, 120.0800),
    '河上镇': (29.8450, 120.0350), '楼塔镇': (29.8150, 120.0000), '浦阳镇': (29.8800, 120.1160),
    '进化镇': (29.8750, 120.1650), '所前镇': (29.9100, 120.2400), '衙前镇': (30.0700, 120.3600),
    '瓜沥镇': (30.1750, 120.4650), '益农镇': (30.1650, 120.5050), '党湾镇': (30.1800, 120.4650),
    '径山镇': (30.4200, 119.9900), '其余镇街': (30.1838, 120.2643),
}
NATIONAL_IDS = tuple(key for key, item in SOURCE_INDEX.items()
                     if item['group'].startswith('国家') or key in ('R29', 'R30', 'R31', 'R32'))
TRAFFIC_SOURCE = 'https://hwyst.hangzhou.com.cn/mtld/content/2026-01/20/content_9164979.htm'
POWER_SOURCE = 'https://power.larc.nasa.gov/docs/services/api/temporal/daily/'


def archived_pdf(source_id):
    if source_id not in SOURCE_INDEX or SOURCE_INDEX[source_id]['archive_state'] != '已归档':
        return None
    return next((path for path in LIBRARY.glob(f'*/{source_id}_*.pdf') if path.is_file()), None)


def source_record(source_id):
    item = SOURCE_INDEX.get(source_id)
    if item is None:
        return {'id': source_id, 'name': source_id, 'code': '', 'scope': '', 'status': '未归档', 'url': '', 'pdf': None}
    return {'id': source_id, 'name': item['name'], 'code': item['identifier'], 'scope': item['scope'],
            'status': item['archive_state'], 'url': item['url'],
            'pdf': f'/standards/{source_id}' if archived_pdf(source_id) else None}


def project_location(data, checked=None):
    matched = checked if checked is not None else address_context(data)
    if matched['selected']['province']:
        return tuple(matched['location'][key] for key in REGION_KEYS)
    supplied = tuple(str(data.get(key) or '').strip()[:48] for key in REGION_KEYS)
    address = re.sub(r'\s+', '', str(data.get('address') or ''))[:180]
    short = ('浙江', '杭州', '萧山', '新街')
    if re.match(r'^(?:浙江省?)?(?:杭州市?)?萧山区新街街道', address) and not any(supplied):
        return PILOT
    municipality = re.match(r'^(北京市|天津市|上海市|重庆市)(?:市辖区)?'
                            r'([\u4e00-\u9fff]{1,13}?(?:自治县|区|县))'
                            r'([\u4e00-\u9fff]{1,13}?(?:街道|镇|乡))?', address)
    if municipality and not any(supplied):
        name, district, town = municipality.groups()
        return name, name, district, town or supplied[3]
    units = re.match(r'^([\u4e00-\u9fff]{2,13}?(?:省|自治区))([\u4e00-\u9fff]{2,13}?(?:市|自治州|地区))'
                     r'([\u4e00-\u9fff]{1,13}?(?:自治县|县|区|市))([\u4e00-\u9fff]{1,13}?(?:街道|镇|乡))', address)
    if units and not any(supplied):
        return units.groups()
    return tuple(label if value in (label, shorthand) else value for value, label, shorthand in zip(supplied, PILOT, short))


def regional_case_records(location):
    """Return only province-wide references and sources matching their declared locality."""
    try:
        catalog = json.loads(REGIONAL_CASES.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return []
    if not isinstance(catalog, list):
        return []
    def normalized(value):
        return re.sub(r'(?:维吾尔自治区|壮族自治区|回族自治区|自治区|自治州|地区|省|市|区|县|街道|镇|乡)$', '',
                      str(value or '').strip())
    rows = [row for row in catalog if normalized(row.get('province')) == normalized(location[0])
            and all(normalized(row[key]) == normalized(actual)
                    for key, actual in zip(REGION_KEYS[1:], location[1:]) if row.get(key))]
    rows.sort(key=lambda row: (-sum(bool(row.get(key)) for key in REGION_KEYS[1:]), row['id']))
    return [{'id': row['id'], 'name': f"在地案例 · {row['name']}", 'url': row['url'], 'scope': row['place'],
             'status': row['license'], 'usage': row['usage'], 'evidence': row['evidence'],
             'detail': f"{row['detail']}（案例来源：{row['place']}）"} for row in rows]


def json_mapping(path):
    try:
        return json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}


def regional_materials(administrative, pilot=False):
    catalog = json_mapping(REGIONAL_CATALOG).get('regions', {})
    regions = [(item['code'], catalog[item['code']]) for key in reversed(REGION_KEYS)
               if (item := administrative['selected'][key]) and item['code'] in catalog]
    local = [row | {'region_code': code} for code, region in regions for row in region.get('local', ())]
    environment = [row | {'region_code': code} for code, region in regions for row in region.get('environment', ())]
    selected = next(((code, region) for code, region in regions if region.get('point')), None)
    climate = None
    if selected:
        code, region = selected
        point = region['point'] | {'region_code': code, 'place': region['place'], 'purpose': 'regional_reference'}
        source = next((row['url'] for row in environment if row['id'] == point['source_id']), None)
        if source:
            point['source'] = source
        climate = json_mapping(REGIONAL_CLIMATE).get(code)
        if climate and (climate['lat'], climate['lon']) != (point['lat'], point['lon']):
            climate = None
    elif pilot:
        point = {'lat': 30.2, 'lon': 120.3, 'region_code': '330109012000', 'place': '萧山新街区域样点',
                 'kind': 'regional_sample', 'purpose': 'regional_reference', 'source': POWER_SOURCE}
    else:
        # 无区域样点：按 镇街→区县→地市→省 层级回退到区划中心近似点
        location = administrative.get('location') or {}
        codes = administrative.get('selected') or {}
        point = None
        for key in reversed(REGION_KEYS):
            name = location.get(key)
            if not name or name not in ADMIN_POINTS:
                continue
            lat, lon = ADMIN_POINTS[name]
            code = codes.get(key)['code'] if codes.get(key) else ''
            point = {'lat': lat, 'lon': lon, 'region_code': code, 'place': f'{name}中心近似',
                     'kind': 'admin_center_approx', 'purpose': 'regional_reference', 'source': None}
            break
        if point is None:
            return {'local': local, 'environment': environment, 'point': None, 'climate': None}

    lat, lon = point['lat'], point['lon']
    point['solar_noon_altitude_deg'] = {
        f'{month:02d}-21': round(solar_position(date(2026, month, 21).timetuple().tm_yday,
                                                720 + 4*(120 - lon), lat, lon)[0], 1)
        for month in (6, 12)}
    environment.append({'id': 'G-REFERENCE', 'name': point['place'] + ' · 区域参考点与太阳高度',
                        'region_code': point['region_code'], 'url': point.get('source'),
                        'detail': f"{lat:.4f}°N、{lon:.4f}°E，典型日太阳正午高度 "
                                  f"6月21日 {point['solar_noon_altitude_deg']['06-21']:g}°、"
                                  f"12月21日 {point['solar_noon_altitude_deg']['12-21']:g}°。"
                                  "按参考点估算，宗地经纬度及邻房遮挡待核。"})
    if climate:
        seasons = '，'.join(f"{name}季 {row['temperature_c']:g}°C、日均降水 {row['rain_mm_day']:g} mm、"
                            f"主导风 {row['prevailing_from'] or '待核'}向"
                            for name, row in climate['seasons'].items())
        environment.append({'id': 'W-REGIONAL', 'name': 'NASA POWER · 区域季节气候',
                            'region_code': point['region_code'], 'url': climate['source'],
                            'detail': f"{climate['start']} 至 {climate['end']}（{climate['days']} 天）"
                                      f"，{seasons}。格点样本供概念比选，工程气候参数待核。"})
    return {'local': local, 'environment': environment, 'point': point, 'climate': climate}


def region_context(data):
    admin = address_context(data)
    province, city, district, town = location = project_location(data, admin)
    local_ids = []
    environment = []
    traffic = []
    missing = []
    in_zhejiang = province == PILOT[0]
    in_hangzhou = in_zhejiang and city == PILOT[1]
    in_xiaoshan = in_hangzhou and district == PILOT[2]
    in_pilot = in_xiaoshan and town == PILOT[3]
    if in_zhejiang:
        local_ids += ['R33', 'R34', 'R38', 'R39', 'R40', 'R41']
        environment.append(source_record('R48') | {'detail': '省级在线底图入口。地块红线和地块坐标需以正式资料确认。'})
    if in_hangzhou:
        local_ids += ['R42', 'R45']
        environment.append(source_record('R50') | {'detail': '杭州公开水域名录。按项目实际位置核对是否涉及。'})
    if in_xiaoshan:
        local_ids.append('R43')
        environment.append(source_record('R51') | {'detail': '萧山区风险隐患资料入口，地块风险须作专项核对。'})
    if in_pilot:
        local_ids += ['R44', 'R47']
        traffic = [{'name': '通城高架路', 'detail': '区域交通资料，含新街街道；未确认与项目出入口的关系。', 'url': TRAFFIC_SOURCE},
                   source_record('R47') | {'detail': '草案中的道路和轨道线网用于查资料，批复后方可作为规划依据。'}]
        try:
            terrain = json.loads((REGIONAL_DATA / 'Copernicus_合成点坡度试算.json').read_text(encoding='utf-8-sig'))
            elevation, slope = terrain['height_m_approx'], terrain['surface_slope_deg_approx']
            if isinstance(elevation, (int, float)) and isinstance(slope, (int, float)):
                environment.append(source_record('R49') | {'detail': f'120.3°E、30.2°N 区域样点，表面高程约 {elevation:g} m，坡度约 {slope:g}°。场地设计须用测绘标高。'})
        except (OSError, ValueError, KeyError):
            missing.append('区域地形样点文件缺失，待补查。')
        try:
            with (REGIONAL_DATA / 'NASA_POWER_2024_分季参考.csv').open(encoding='utf-8-sig', newline='') as stream:
                wind = [f'{record["2024分季"][0]}季 {record["主导风向扇区（来向）"]}，均速 {record["10m日风速均值_m_s"]} m/s，日均降水 {record["日降水均值_mm_day"]} mm' for record in DictReader(stream)]
            if wind:
                environment.append({'id': 'W01', 'name': 'NASA POWER · 区域风况与降水', 'url': POWER_SOURCE,
                                    'detail': f'120.3°E、30.2°N，2024 年网格样点。{"；".join(wind)}。'})
        except (OSError, ValueError, KeyError):
            missing.append('区域气候数据文件缺失，待补查。')
    if in_zhejiang:
        environment.append(source_record('R52') | {'detail': '气象格点产品入口。工程风压和气候设计参数按适用规范核对。'})
    cases = regional_case_records(location) if province else []
    compiled = regional_materials(admin, in_pilot)
    local = [source_record(key) for key in local_ids] + compiled['local']
    environment.extend(compiled['environment'])
    if not all(location):
        missing.append('补齐省、市、县区和乡镇街道后匹配地方资料。')
    elif not in_pilot and not local:
        missing.append('该地址尚无已核验的乡镇规则包和区域环境样点。')
    elif in_pilot and data.get('outside_ring') != 'yes':
        missing.append('新街规则须核实地块处于文件规定的绕城范围外。')
    if province and not compiled['point']:
        missing.append('当前地址缺少已查证的参考经纬度。可在方案台输入宗地坐标后计算日照。')
    missing.append('地块坐标、正式图则、道路红线与允许开口、现场高程和工程气候参数须按项目资料核实。')
    if province and not cases:
        missing.append('当前地址暂无匹配的在地农房案例，可继续补充属地图集或案例。')
    if admin['status'] in ('manual', 'coverage_gap'):
        missing.append('部分行政区未在当前区划快照匹配，请按属地民政资料核对。手工录入仍可保留。')
    return {'location': dict(zip(REGION_KEYS, location)), 'pilot': in_pilot,
            'administrative': admin,
            'reference_point': compiled['point'], 'regional_climate': compiled['climate'],
            'national': [source_record(key) for key in NATIONAL_IDS], 'local': local,
            'environment': environment + cases, 'traffic': traffic, 'regional_cases': cases, 'missing': missing}
