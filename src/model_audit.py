"""Compare PDF geometry with independently sampled, floor-local WebGL mesh bounds (metres)."""
from math import isfinite


def _number(v):
    return type(v) in (int, float) and isfinite(v) and abs(v) < 1e6


def _box(value):
    return (isinstance(value, list) and len(value) == 6 and all(map(_number, value))
            and all(a <= b for a, b in zip(value, value[3:])))


def compare(parsed, model):
    checks = []
    measured = parsed.get('measured') or {}
    live = isinstance(model, dict) and model.get('source') == 'webgl-local-v1'
    exact = bool(measured.get('exact') and live)
    levels = parsed.get('levels') or []
    scene = model or {}

    def add(item, drawing='', ref='', ok=None, diff=None, note='', level=None, frame=None):
        checks.append(dict(item=item, drawing=drawing, ref=ref, ok=ok, note=note,
                           diff_m=None if diff is None else round(diff, 5), level=level, frame=frame))

    def metric(item, expected, actual, level=None):
        if not (_number(expected) and _number(actual)):
            add(item, expected, actual, note='缺少可量测构件', level=level)
            return
        delta = abs(expected - actual)
        add(item, round(expected, 4), round(actual, 4), delta <= .001001, delta, level=level)

    def finish():
        results = {name:sum(c['ok'] is value for c in checks)
                   for name, value in [('matched',True),('different',False),('pending',None)]}
        checks.sort(key=lambda c: 0 if c['ok'] is False else 1 if c['ok'] is None else 2)
        return dict(checks=checks, counts=results, exact=exact,
                    summary='差异 {different} 项 · 待核 {pending} 项 · 一致 {matched} 项'.format(**results),
                    scope=('按图集内嵌参数与当前模型局部坐标核对，尺寸容差 1 mm。剖切和爆炸间距不计入。'
                           if exact else '缺少同源米制图集或实测网格。统计仅供定位，不计为一致。'),
                    parsed={k:parsed.get(k) for k in ('floors','floor_height_m','height_m','roof','location','style_key')})

    if not exact:
        add('模型量测',note='请先生成整套模型再复核' if not live else '外部图或旧图缺少可靠的构件坐标')
        for i, lv in enumerate(levels):
            add(f'{i+1} 层门窗',f"{len(lv.get('doors',[]))} 门 / {len(lv.get('windows',[]))} 窗",
                note='仅为图面提取数量',level=i)
        return finish()

    if scene.get('style_key') and parsed.get('style_key') and scene['style_key'] != parsed['style_key']:
        from arch_style import style_info
        add('风貌试看',style_info(parsed['style_key'])['label'],style_info(scene['style_key'])['label'],False,
            note='当前模型使用临时风貌，原图未改。切回图纸风格或重新出图后再核对。')
    if parsed.get('page_binding') is False:
        add('图页版本',note='旧版图集未绑定页指纹，仅比较内嵌参数与模型。请对照原图复核。')
    actual = scene.get('levels')
    if not isinstance(actual,list) or len(actual)>24 or any(not isinstance(v,dict) for v in actual):
        raise ValueError('楼层量测数据无效')
    count = sum(_box(lv.get('slab')) for lv in actual)
    add('楼板层数',len(levels),count,count == len(levels) == len(actual),note='按实际楼板统计')
    for i, lv in enumerate(levels):
        sample = actual[i] if i<len(actual) else {}
        title = f'{i+1} 层 · '
        slab = sample.get('slab')
        if not _box(slab):
            add(title+'楼板','有','未检出',False,level=i)
        else:
            x0,y0,z0,x1,y1,z1 = slab
            # w_m/d_m are display values rounded to centimetres. Use the original plan extent.
            bounds = lv['plan_bounds_m']
            err = max(abs(x-y) for x,y in zip(bounds,(x0,y0,x1,y1)))
            add(title+'楼板平面范围',' × '.join(f'{d:.3f}' for d in (bounds[2]-bounds[0],bounds[3]-bounds[1])),
                f'{x1-x0:.3f} × {y1-y0:.3f}',err<=.001001,err,'含四边偏移',i)
            metric(title+'楼面标高',lv.get('elevation'),z1,i)
        if not _box(sample.get('wall')):
            add(title+'墙体','有','未检出',False,level=i)
        else:
            metric(title+'墙底标高',lv.get('elevation'),sample['wall'][2],i)
            if _number(lv.get('height')) and _number(lv.get('elevation')):
                metric(title+'墙顶标高',lv['elevation']+lv['height']-.15,sample['wall'][5],i)
        if (lv.get('stairs') or {}).get('has_down') and lv['stairs'].get('void'):
            blocked = sample.get('voidBlocked')
            add(title+'楼梯洞与楼板','楼梯洞留空',
                '未量测' if type(blocked)!=bool else '楼板侵入' if blocked else '洞口留空',
                not blocked if type(blocked)==bool else None,level=i,note='按洞口内缩 2 mm 核对')
        if i+1<len(levels):
            add(title+'楼梯梯段', '有' if lv.get('stairs') else '待核',
                '有' if sample.get('steps') else '未检出',
                bool(sample.get('steps')) if lv.get('stairs') else None,level=i)
        expected = {o['frame']:o for kind in ('doors','windows') for o in lv.get(kind,())}
        blocked = sample.get('blocked')
        if blocked is None:
            add(title+'洞口与墙体',note='未量测墙面是否穿过门窗洞口',level=i)
        elif not isinstance(blocked,list) or len(blocked)>512 or any(
                not isinstance(k,str) or k not in expected for k in blocked):
            raise ValueError('墙体核对记录无效')
        elif not blocked:
            add(title+'洞口与墙体',f'{len(expected)} 处','无墙面侵入',True,level=i,note='洞口内缩 2 mm 检测')
        else:
            for key in sorted(set(blocked)):
                add(title+expected[key]['label']+'与墙体','洞口留空','墙面侵入',False,
                    note='请核对墙体是否封堵洞口',level=i,frame=key)
        frames = sample.get('frames',[])
        if not isinstance(frames,list) or len(frames)>512 or any(not isinstance(o,dict) for o in frames):
            raise ValueError('门窗量测记录无效')
        seen = set()
        for row in frames:
            key = row.get('frame')
            if not isinstance(key,str) or len(key)>40:
                raise ValueError('构件编号无效')
            if key in seen or key not in expected:
                add(title+key,'无对应洞口','重复或多余框体',False,level=i,frame=key)
                continue
            seen.add(key)
            op = expected[key]
            label = title+op['label']
            if not _box(row.get('bounds')):
                add(label,'有','缺少框体尺寸',level=i,frame=key)
                continue
            a,b,c,d = op['at']
            x,y,z,u,v,t = row['bounds']
            axis = (c-a > d-b)
            want = ((a+c)/2,(b+d)/2,max(c-a,d-b),lv['elevation']+op['sill'],lv['elevation']+op['head'])
            got = ((x+u)/2,(y+v)/2,max(u-x,v-y),z,t)
            errors = [abs(q-r) for q,r in zip(want,got)]
            bad = [name for name,delta in zip(('横向','纵向','宽度','底标高','顶标高'),errors) if delta>.001001]
            if axis != (u-x>v-y):
                bad.append('轴向')
            def show(p):
                return '({:.3f}, {:.3f}) · 宽 {:.3f} · {:.3f} 至 {:.3f}'.format(*p)
            add(label,show(want),show(got),not bad,max(errors),'、'.join(bad),i,key)
        for key in sorted(expected.keys()-seen):
            add(title+expected[key]['label'],'有','缺失框体',False,level=i,frame=key)
    roof = scene.get('roof') or {}
    expected_pitch = (parsed.get('ridge_m') or 0) > (parsed.get('eave_m') or 0)+.01
    kind = '坡屋面' if expected_pitch else '平屋面'
    if not _box(roof.get('bounds')):
        add('屋面',kind,'未检出',False)
    else:
        pitched = roof.get('name')=='Roof'
        add('屋面类型',kind,'坡屋面' if pitched else '平屋面',pitched==expected_pitch)
        metric('屋脊标高' if expected_pitch else '屋面标高',
               parsed.get('ridge_m') if expected_pitch else parsed.get('eave_m'),roof['bounds'][5])
    wall = parsed.get('courtyard_wall') or {}
    current = scene.get('courtyard') or {}
    if wall.get('form'):
        ok = current.get('form')==wall['form'] if current.get('form') else None
        names = {'fence':'通透围栏','wall':'实体墙'}
        add('院墙形式',names.get(wall['form']),names.get(current.get('form')),ok,note='核对当前设置与图集')
        metric('院墙设置高度',wall.get('height_m'),current.get('height'))
    else:
        add('院墙参数',note='图集未记录院墙参数')
    for message in measured.get('warnings',[])[:15]:
        add('建模提示',note=str(message)[:200])
    return finish()
