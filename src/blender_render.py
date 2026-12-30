# -*- coding: utf-8 -*-
"""Blender 无头渲染管线：把 3D 页的场景参数重建为 Blender 场景，Cycles 渲染照片级效果图。

场景参数（前端 3D 页传入）：
  floors, floor_h, w, d, roof, style, yard_w, yard_d,
  eave_m, ridge_m（可空，双坡屋面的檐口/屋脊标高）,
  levels: [{d}, ...] 各层进深（退台）, cam: {azim, elev, dist}
"""
from __future__ import annotations

import json
import math
import queue
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path

def _find_blender() -> str:
    """定位 Blender：环境变量 BLENDER_EXE → Blender Foundation 安装目录（自动适配 4.4 / 5.x）→ PATH。"""
    import glob
    import os
    import shutil
    candidates = []
    env = os.environ.get('BLENDER_EXE')
    if env:
        candidates.append(env)

    def version_key(path):
        name = os.path.basename(os.path.dirname(path))
        numbers = ''.join(ch if (ch.isdigit() or ch == '.') else ' ' for ch in name).split()
        try:
            return tuple(int(part) for part in numbers[0].split('.'))
        except (IndexError, ValueError):
            return (0,)

    for root in (r'C:\Program Files\Blender Foundation', r'C:\Program Files (x86)\Blender Foundation'):
        files = glob.glob(os.path.join(root, 'Blender *', 'blender.exe'))
        candidates.extend(sorted(files, key=version_key, reverse=True))
        candidates.append(os.path.join(root, 'Blender', 'blender.exe'))
    which = shutil.which('blender')
    if which:
        candidates.append(which)
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return env or r'C:\Program Files\Blender Foundation\Blender 4.4\blender.exe'


BLENDER_EXE = _find_blender()
RENDER_OUT = Path(__file__).resolve().parent.parent / 'output' / 'renders'
TEXTURE_DIR = Path(__file__).resolve().parent.parent / 'assets' / 'textures'

STYLES = {
    'xinjie': {'wall': (0.96, 0.94, 0.90), 'tex': 'plaster', 'roof': (0.16, 0.17, 0.20)},
    'zhedong': {'wall': (0.45, 0.47, 0.51), 'tex': 'bricks', 'roof': (0.18, 0.20, 0.24)},
    'modern': {'wall': (0.83, 0.85, 0.87), 'tex': 'plaster', 'roof': (0.21, 0.24, 0.28)},
    'minnan': {'wall': (0.61, 0.29, 0.22), 'tex': 'bricks', 'roof': (0.60, 0.27, 0.21), 'stone': (0.86, 0.82, 0.74)},
    'huizhou': {'wall': (0.95, 0.94, 0.91), 'tex': 'plaster', 'roof': (0.55, 0.58, 0.62), 'stone': (0.72, 0.70, 0.67)},
    'suzhou': {'wall': (0.95, 0.94, 0.91), 'tex': 'plaster', 'roof': (0.56, 0.59, 0.62), 'stone': (0.68, 0.68, 0.66)},
    'european': {'wall': (0.91, 0.87, 0.81), 'tex': 'plaster', 'roof': (0.66, 0.70, 0.75), 'stone': (0.86, 0.82, 0.74)},
}
TEX_FILES = {
    'plaster': 'Plaster007_1K-JPG/Plaster007_1K-JPG',
    'bricks': 'Bricks059_1K-JPG/Bricks059_1K-JPG',
}


def _f(v):
    return f'{v:.4f}'


def build_script(scene: dict, out_png: str, out_glb: str = '') -> str:
    """生成 bpy 脚本字符串（渲染 PNG，可选导出 GLB）。"""
    floors = max(1, int(scene.get('floors') or 2))
    floor_h = float(scene.get('floor_h') or 3.0)
    w = float(scene.get('w') or 10.0)
    d = float(scene.get('d') or 10.0)
    roof = scene.get('roof') or 'gable'
    style_key = scene.get('style') or 'xinjie'
    style = STYLES.get(style_key, STYLES['xinjie'])
    yard_w = float(scene.get('yard_w') or 20.0)
    yard_d = float(scene.get('yard_d') or 28.0)
    levels = scene.get('levels') or []
    cam = scene.get('cam') or {}
    azim = math.radians(float(cam.get('azim', 40)))
    elev = math.radians(float(cam.get('elev') or 12))
    cam_dist = float(cam.get('dist') or max(28.0, yard_d * 1.6))
    eave_m = scene.get('eave_m')
    ridge_m = scene.get('ridge_m')
    if eave_m and ridge_m and float(ridge_m) > float(eave_m) + 0.01:
        roof_h = max(1.2, min(4.5, float(ridge_m) - float(eave_m)))
    else:
        roof_h = max(1.5, min(2.6, w * 0.18))
    total_h = floors * floor_h
    exposure = float(scene.get('exposure') if scene.get('exposure') is not None else -1.0)
    sun_energy = float(scene.get('sun_energy') or 1.4)
    sky_altitude = float(scene.get('sky_altitude') or 120)
    sun_elev_deg = float(scene.get('sun_elev_deg') or 30)
    samples = max(8, min(2048, int(scene.get('samples') or 96)))
    resolution_x = max(320, min(4096, int(scene.get('resolution_x') or 1440)))
    resolution_y = max(240, min(4096, int(scene.get('resolution_y') or 900)))

    wall_rgb = style['wall']
    roof_rgb = style['roof']
    tex_base = str(TEXTURE_DIR / TEX_FILES[style['tex']]).replace('\\', '/')
    tile_tex = str(TEXTURE_DIR / 'Tiles074_1K-JPG/Tiles074_1K-JPG').replace('\\', '/')

    layer_depths = []
    for i in range(floors):
        if i < len(levels):
            layer_depths.append(min(float(levels[i].get('d') or d), d))
        else:
            layer_depths.append(layer_depths[-1] if layer_depths else d)
    layer_depths_json = json.dumps(layer_depths)

    gate = 2.6
    ch = 1.95
    cw = 0.26
    seg_w = max(0.5, (yard_w - gate) / 2)
    ov = 0.55  # 屋面出檐
    house_y = -((yard_d - d) / 2 - 1.5)

    return f'''import bpy, math
from mathutils import Vector

# ---------- 清场 ----------
bpy.ops.wm.read_factory_settings(use_empty=True)

# ---------- 渲染设置 ----------
sc = bpy.context.scene
sc.render.engine = 'CYCLES'
cy = sc.cycles
try:
    cy.device = 'GPU'
except Exception:
    pass
cy.samples = {samples}
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.025
cy.use_denoising = True
try:
    cy.denoiser = 'OPENIMAGEDENOISE'
    cy.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
except Exception:
    pass
cy.max_bounces = 8
cy.diffuse_bounces = 4
cy.glossy_bounces = 4
cy.transmission_bounces = 8
try:
    cy.sample_clamp_indirect = 8.0
except Exception:
    pass
sc.render.resolution_x = {resolution_x}
sc.render.resolution_y = {resolution_y}
PNG_PATH = {out_png!r}
sc.view_settings.view_transform = 'AgX'
try:
    sc.view_settings.look = 'AgX - Punchy'
except Exception:
    pass
sc.view_settings.exposure = {_f(exposure)}

# ---------- 世界：Nishita 天空 + 太阳 ----------
world = bpy.data.worlds.new('World')
sc.world = world
world.use_nodes = True
nt = world.node_tree
for n in nt.nodes:
    nt.nodes.remove(n)
sky = nt.nodes.new('ShaderNodeTexSky')
try:
    sky.sky_type = 'MULTIPLE_SCATTERING'
except Exception:
    try:
        sky.sky_type = 'NISHITA'
    except Exception:
        pass
sky.sun_elevation = math.radians({_f(sun_elev_deg)})
sky.sun_rotation = math.radians(65)
sky.altitude = {_f(sky_altitude)}
out_w = nt.nodes.new('ShaderNodeOutputWorld')
nt.links.new(sky.outputs[0], out_w.inputs[0])

sun = bpy.data.lights.new('Sun', 'SUN')
sun.energy = {_f(sun_energy)}
sun.angle = math.radians(2.5)
sun_obj = bpy.data.objects.new('Sun', sun)
sc.collection.objects.link(sun_obj)
sun_dir = Vector((math.cos(math.radians({_f(sun_elev_deg)})) * math.sin(math.radians(25)),
                  math.cos(math.radians({_f(sun_elev_deg)})) * math.cos(math.radians(25)),
                  math.sin(math.radians({_f(sun_elev_deg)}))))
sun_obj.rotation_euler = sun_dir.to_track_quat('-Z', 'Y').to_euler()

# ---------- 材质 ----------
def tex_node(nt, img_path, label, scale, colorspace='sRGB'):
    img = bpy.data.images.load(img_path)
    img.colorspace_settings.name = colorspace
    t = nt.nodes.new('ShaderNodeTexImage')
    t.image = img
    t.extension = 'REPEAT'
    t.label = label
    uv = nt.nodes.new('ShaderNodeTexCoord')
    m = nt.nodes.new('ShaderNodeMapping')
    m.inputs['Scale'].default_value = (scale, scale, 1)
    nt.links.new(uv.outputs['Object'], m.inputs['Vector'])
    nt.links.new(m.outputs['Vector'], t.inputs['Vector'])
    return t

def principled(nt):
    """按节点类型取 Principled BSDF（中文界面下节点名会被本地化，不能按 'Principled BSDF' 取）。"""
    for node in nt.nodes:
        if node.type == 'BSDF_PRINCIPLED':
            return node
    return nt.nodes.new('ShaderNodeBsdfPrincipled')

def mat(name, color, rough=0.85, tex=None, tex_scale=2.0, normal=None, rough_tex=None,
        transmission=0.0, ior=1.45):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = principled(nt)
    bsdf.inputs['Base Color'].default_value = (*color, 1.0)
    bsdf.inputs['Roughness'].default_value = rough
    bsdf.inputs['Transmission Weight'].default_value = transmission
    bsdf.inputs['IOR'].default_value = ior
    if tex:
        t = tex_node(nt, tex, 'Color', tex_scale)
        nt.links.new(t.outputs['Color'], bsdf.inputs['Base Color'])
    if rough_tex:
        r = tex_node(nt, rough_tex, 'Rough', tex_scale, 'Non-Color')
        nt.links.new(r.outputs['Color'], bsdf.inputs['Roughness'])
    if normal:
        n_img = tex_node(nt, normal, 'Normal', tex_scale, 'Non-Color')
        n_map = nt.nodes.new('ShaderNodeNormalMap')
        n_map.inputs['Strength'].default_value = 1.0
        nt.links.new(n_img.outputs['Color'], n_map.inputs['Color'])
        nt.links.new(n_map.outputs['Normal'], bsdf.inputs['Normal'])
    return m

mat_wall = mat('Wall', {wall_rgb}, 0.9, {tex_base!r} + '_Color.jpg', 5.0,
               {tex_base!r} + '_NormalGL.jpg', {tex_base!r} + '_Roughness.jpg')
mat_roof = mat('Roof', {roof_rgb}, 0.7, {tile_tex!r} + '_Color.jpg', 6.0,
               {tile_tex!r} + '_NormalGL.jpg', {tile_tex!r} + '_Roughness.jpg')
mat_glass = mat('Glass', (0.86, 0.93, 0.97), 0.06, transmission=1.0)
mat_frame = mat('Frame', (0.13, 0.13, 0.15), 0.45)
mat_trim = mat('Trim', (0.17, 0.17, 0.19), 0.5)
mat_wood = mat('Wood', (0.38, 0.26, 0.16), 0.55)
mat_pave = mat('Pave', (0.55, 0.56, 0.60), 0.9, {tile_tex!r} + '_Color.jpg', 3.2,
               {tile_tex!r} + '_NormalGL.jpg', {tile_tex!r} + '_Roughness.jpg')
mat_wall_c = mat('CourtWall', {wall_rgb}, 0.9, {tex_base!r} + '_Color.jpg', 4.0,
                 {tex_base!r} + '_NormalGL.jpg', {tex_base!r} + '_Roughness.jpg')
mat_bark = mat('Bark', (0.30, 0.22, 0.14), 0.95)
mat_leaf1 = mat('Leaf1', (0.22, 0.34, 0.15), 1.0)
mat_leaf2 = mat('Leaf2', (0.30, 0.44, 0.20), 1.0)

# 草地：程序化双色噪声
m_grass = bpy.data.materials.new('Grass')
m_grass.use_nodes = True
gnt = m_grass.node_tree
g_bsdf = principled(gnt)
g_bsdf.inputs['Roughness'].default_value = 1.0
g_noise = gnt.nodes.new('ShaderNodeTexNoise')
g_noise.inputs['Scale'].default_value = 220.0
g_ramp = gnt.nodes.new('ShaderNodeValToRGB')
g_ramp.color_ramp.elements[0].color = (0.16, 0.26, 0.10, 1.0)
g_ramp.color_ramp.elements[1].color = (0.30, 0.42, 0.19, 1.0)
gnt.links.new(g_noise.outputs['Fac'], g_ramp.inputs['Fac'])
gnt.links.new(g_ramp.outputs['Color'], g_bsdf.inputs['Base Color'])
mat_grass = m_grass

def box(name, sx, sy, sz, x, y, z, material, rz=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(x, y, z))
    o = bpy.context.object
    o.name = name
    o.scale = (sx, sy, sz)
    o.rotation_euler = (0, 0, rz)
    if material:
        o.data.materials.append(material)
    return o

# ---------- 院落地坪（铺装）与草地 ----------
box('Yard', {_f(yard_w)}, {_f(yard_d)}, 0.12, 0, 0, -0.06, mat_pave)
box('Grass', 260, 260, 0.1, 0, 0, -0.12, mat_grass)

# ---------- 院墙（留南侧门洞，墙顶压条） ----------
for name, sx, sy, x, y in (
        ('CW_front_l', {_f(seg_w)}, {cw}, {_f(-(gate / 2 + seg_w / 2))}, {_f(yard_d / 2)}),
        ('CW_front_r', {_f(seg_w)}, {cw}, {_f(gate / 2 + seg_w / 2)}, {_f(yard_d / 2)}),
        ('CW_left', {cw}, {_f(yard_d)}, {_f(-yard_w / 2)}, 0),
        ('CW_right', {cw}, {_f(yard_d)}, {_f(yard_w / 2)}, 0),
        ('CW_back', {_f(yard_w)}, {cw}, 0, {_f(-yard_d / 2)})):
    box(name, sx, sy, {ch}, x, y, {ch / 2}, mat_wall_c)
    box(name + '_cap', sx + 0.06, sy + 0.06, 0.08, x, y, {ch + 0.04}, mat_trim)

# ---------- 建筑（分层 + 退台） ----------
house_y = -{_f((yard_d - d) / 2 - 1.5)}
for fi in range({floors}):
    dep = {layer_depths_json}[fi]
    z0 = fi * {_f(floor_h)}
    box(f'Floor{{fi}}', {_f(w)}, dep, {_f(floor_h)}, 0, house_y, z0 + {_f(floor_h / 2)}, mat_wall)

# ---------- 屋顶（双坡棱柱 + 出檐 + 封檐板 + 屋脊） ----------
if {roof!r} == 'gable':
    rh = {_f(roof_h)}
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, house_y, {_f(total_h)}))
    roof_obj = bpy.context.object
    roof_obj.name = 'Roof'
    roof_obj.scale = ({_f(w / 2 + ov)}, {_f((d / 2 + ov) / 0.7071)}, {_f(roof_h * 1.4142)})
    roof_obj.rotation_euler.x = math.radians(45)
    roof_obj.data.materials.append(mat_roof)
    # 封檐板（前后檐口）
    box('FasciaF', {_f(w + 2 * ov)}, 0.07, 0.16, 0, {_f(house_y + d / 2 + ov)}, {_f(total_h - 0.02)}, mat_trim)
    box('FasciaB', {_f(w + 2 * ov)}, 0.07, 0.16, 0, {_f(house_y - d / 2 - ov)}, {_f(total_h - 0.02)}, mat_trim)
    # 山墙压条
    box('GableE', 0.07, {_f(d / 2 + ov)}, 0.16, {_f(w / 2 + ov)}, {_f(house_y)}, {_f(total_h - 0.02)}, mat_trim)
    box('GableW', 0.07, {_f(d / 2 + ov)}, 0.16, {_f(-(w / 2 + ov))}, {_f(house_y)}, {_f(total_h - 0.02)}, mat_trim)
    # 屋脊
    box('Ridge', {_f(w + 2 * ov)}, 0.10, 0.06, 0, {_f(house_y)}, {_f(total_h + roof_h)}, mat_trim)

# ---------- 门窗（带框与窗台） ----------
def window(fx, fy, wz, ww=1.5, wh=1.45, wm=None):
    glass = box('WinGlass', ww, 0.05, wh, fx, fy, wz, mat_glass)
    t = 0.06
    box('FrL', t, 0.10, wh + 2 * t, fx - ww / 2 - t / 2, fy, wz, mat_frame)
    box('FrR', t, 0.10, wh + 2 * t, fx + ww / 2 + t / 2, fy, wz, mat_frame)
    box('FrT', ww + 2 * t, 0.10, t, fx, fy, wz + wh / 2 + t / 2, mat_frame)
    box('FrB', ww + 2 * t, 0.10, t, fx, fy, wz - wh / 2 - t / 2, mat_frame)
    box('Sill', ww + 0.14, 0.16, 0.06, fx, fy + 0.02, wz - wh / 2 - 0.05, mat_trim)

def door(fx, fy, z0):
    box('DoorLeaf', 0.92, 0.06, 2.15, fx, fy, z0 + 1.075, mat_wood)
    t = 0.06
    box('DrL', t, 0.10, 2.15 + 2 * t, fx - 0.52, fy, z0 + 1.075, mat_frame)
    box('DrR', t, 0.10, 2.15 + 2 * t, fx + 0.52, fy, z0 + 1.075, mat_frame)
    box('DrT', 0.92 + 2 * t, 0.10, t, fx, fy, z0 + 2.15 + t, mat_frame)
    box('Step', 1.1, 0.3, 0.06, fx, fy + 0.12, z0 + 0.03, mat_trim)

for fi in range({floors}):
    dep = {layer_depths_json}[fi]
    z0 = fi * {_f(floor_h)}
    wz = z0 + 1.55
    front_y = house_y + dep / 2 + 0.03
    back_y = house_y - dep / 2 - 0.03
    for fx in (-{_f(w * 0.27)}, {_f(w * 0.27)}):
        window(fx, front_y, wz, 1.5, 1.45)
        window(fx, back_y, wz, 1.3, 1.4)
    window({_f(w / 2 + 0.03)}, house_y - dep * 0.28, wz, 1.2, 1.4)
    if fi == 0:
        door(0, front_y, 0)

# ---------- 树与灌木 ----------
def tree(tx, ty, s, leaf):
    box('Trunk', 0.28 * s, 0.28 * s, 2.2 * s, tx, ty, 1.1 * s, mat_bark)
    for i, (cz, r) in enumerate(((2.25, 1.55), (2.95, 1.3), (3.55, 1.0), (3.95, 0.72), (1.85, 0.95))):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=r * s, location=(tx, ty + 0.08 * s, cz * s))
        cr = bpy.context.object
        cr.name = f'Crown{{i}}'
        cr.scale.z = 0.74
        cr.data.materials.append(leaf)

def shrub(tx, ty, s, leaf):
    for i, (dx, r) in enumerate(((-0.35, 0.5), (0.35, 0.42))):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=r * s, location=(tx + dx * s, ty, 0.3 * s))
        sb = bpy.context.object
        sb.name = f'Shrub{{i}}'
        sb.scale.z = 0.7
        sb.data.materials.append(leaf)

tree({_f(-yard_w * 0.46)}, {_f(yard_d * 0.44)}, 1.0, mat_leaf1)
tree({_f(yard_w * 0.46)}, {_f(yard_d * 0.48)}, 0.85, mat_leaf2)
tree({_f(-yard_w * 0.42)}, {_f(-yard_d * 0.42)}, 0.9, mat_leaf2)
shrub({_f(-yard_w * 0.36)}, {_f(yard_d * 0.30)}, 0.55, mat_leaf1)
shrub({_f(yard_w * 0.36)}, {_f(yard_d * 0.26)}, 0.5, mat_leaf2)

# ---------- 相机（Track To 对准建筑） ----------
look = Vector((0, house_y, {_f(total_h * 0.38)}))
bpy.ops.object.empty_add(location=look)
target = bpy.context.object
target.name = 'CamTarget'
cam_pos = look + Vector((math.sin({_f(azim)}), math.cos({_f(azim)}), 0.0)) * math.cos({_f(elev)}) * {_f(cam_dist)}
cam_pos.z = look.z + math.sin({_f(elev)}) * {_f(cam_dist)}
bpy.ops.object.camera_add(location=cam_pos)
cam_obj = bpy.context.object
sc.camera = cam_obj
cam_obj.rotation_euler = (look - cam_obj.location).to_track_quat('-Z', 'Y').to_euler()
cam_obj.data.lens = 35

# ---------- 渲染 ----------
# save_render writes the literal filename without template expansion.
bpy.ops.render.render(write_still=False)
bpy.data.images["Render Result"].save_render(filepath=PNG_PATH, scene=sc)
print('BLENDER_RENDER_DONE')

# ---------- GLB 导出（与效果图同一场景，含贴图与真实比例） ----------
if {out_glb!r}:
    bpy.ops.export_scene.gltf(
        filepath={out_glb!r}, export_format='GLB', export_apply=True,
        export_image_format='JPEG', export_yup=True)
    print('GLB_EXPORT_DONE')
'''


_MODEL_SCRIPT = r'''import bpy, math, json
from mathutils import Vector
from mathutils.geometry import tessellate_polygon

MODEL = json.loads($$MODEL$$)
STYLE_KEY = '$$STYLE$$'
EXPOSURE = $$EXPOSURE$$
SUN_ENERGY = $$SUN_ENERGY$$
SUN_ELEV = $$SUN_ELEV$$
SKY_ALT = $$SKY_ALT$$
AZIM = $$AZIM$$
ELEV = $$ELEV$$
CAM_DIST = $$CAM_DIST$$
OUT_PNG = $$OUT_PNG$$
OUT_GLB = $$OUT_GLB$$
TEXDIR = $$TEXDIR$$

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = 'CYCLES'
cy = sc.cycles
try:
    cy.device = 'GPU'
except Exception:
    pass
cy.samples = $$SAMPLES$$
cy.use_adaptive_sampling = True
cy.adaptive_threshold = 0.025
cy.use_denoising = True
try:
    cy.denoiser = 'OPENIMAGEDENOISE'
    cy.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
except Exception:
    pass
cy.max_bounces = 8
cy.diffuse_bounces = 4
cy.glossy_bounces = 4
cy.transmission_bounces = 8
try:
    cy.sample_clamp_indirect = 8.0
except Exception:
    pass
sc.render.resolution_x = $$RES_X$$
sc.render.resolution_y = $$RES_Y$$
PNG_PATH = OUT_PNG
sc.view_settings.view_transform = 'AgX'
try:
    sc.view_settings.look = 'AgX - Punchy'
except Exception:
    pass
sc.view_settings.exposure = EXPOSURE

world = bpy.data.worlds.new('World')
sc.world = world
world.use_nodes = True
nt = world.node_tree
for n in list(nt.nodes):
    nt.nodes.remove(n)
sky = nt.nodes.new('ShaderNodeTexSky')
try:
    sky.sky_type = 'MULTIPLE_SCATTERING'
except Exception:
    try:
        sky.sky_type = 'NISHITA'
    except Exception:
        pass
sky.sun_elevation = math.radians(SUN_ELEV)
sky.sun_rotation = math.radians(65)
sky.altitude = SKY_ALT
try:
    sky.sun_disc = False
except Exception:
    pass
bg = nt.nodes.new('ShaderNodeBackground')
bg.inputs['Strength'].default_value = 0.55
nt.links.new(sky.outputs[0], bg.inputs['Color'])
out_w = nt.nodes.new('ShaderNodeOutputWorld')
nt.links.new(bg.outputs[0], out_w.inputs['Surface'])

sun = bpy.data.lights.new('Sun', 'SUN')
sun.energy = SUN_ENERGY
sun.angle = math.radians(2.5)
sun_obj = bpy.data.objects.new('Sun', sun)
sc.collection.objects.link(sun_obj)
sun_dir = Vector((math.cos(math.radians(SUN_ELEV)) * math.sin(math.radians(25)),
                  math.cos(math.radians(SUN_ELEV)) * math.cos(math.radians(25)),
                  math.sin(math.radians(SUN_ELEV))))
# 太阳灯沿 -Z 发光：方向应为太阳指向地面的反方向（原实现把灯指向了天上，导致没有直射光）
sun_obj.rotation_euler = (-sun_dir).to_track_quat('-Z', 'Y').to_euler()

STYLES = {
    'xinzhongshi': {'wall': (0.94, 0.92, 0.88), 'tex': 'Plaster007_1K-JPG/Plaster007_1K-JPG', 'roof': (0.20, 0.21, 0.23)},
    'xinjie': {'wall': (0.96, 0.94, 0.90), 'tex': 'Plaster007_1K-JPG/Plaster007_1K-JPG', 'roof': (0.16, 0.17, 0.20)},
    'zhedong': {'wall': (0.45, 0.47, 0.51), 'tex': 'Bricks059_1K-JPG/Bricks059_1K-JPG', 'roof': (0.18, 0.20, 0.24)},
    'modern': {'wall': (0.83, 0.85, 0.87), 'tex': 'Plaster007_1K-JPG/Plaster007_1K-JPG', 'roof': (0.21, 0.24, 0.28)},
    'minnan': {'wall': (0.61, 0.29, 0.22), 'tex': 'Bricks059_1K-JPG/Bricks059_1K-JPG', 'roof': (0.60, 0.27, 0.21), 'stone': (0.86, 0.82, 0.74), 'trim': (0.86, 0.82, 0.74)},
    'huizhou': {'wall': (0.95, 0.94, 0.91), 'tex': 'Plaster007_1K-JPG/Plaster007_1K-JPG', 'roof': (0.55, 0.58, 0.62), 'stone': (0.72, 0.70, 0.67), 'trim': (0.08, 0.08, 0.085)},
    'suzhou': {'wall': (0.95, 0.94, 0.91), 'tex': 'Plaster007_1K-JPG/Plaster007_1K-JPG', 'roof': (0.56, 0.59, 0.62), 'stone': (0.68, 0.68, 0.66), 'trim': (0.08, 0.085, 0.09)},
    'european': {'wall': (0.91, 0.87, 0.81), 'tex': 'Plaster007_1K-JPG/Plaster007_1K-JPG', 'roof': (0.66, 0.70, 0.75), 'stone': (0.86, 0.82, 0.74), 'trim': (0.30, 0.28, 0.25)},
}
style = STYLES.get(STYLE_KEY, STYLES['xinjie'])
NEO = STYLE_KEY == 'xinzhongshi'
tex_base = TEXDIR + '/' + style['tex']
tile_tex = TEXDIR + '/Tiles074_1K-JPG/Tiles074_1K-JPG'

def tex_node(nt, img_path, label, scale, colorspace='sRGB'):
    img = bpy.data.images.load(img_path)
    img.colorspace_settings.name = colorspace
    t = nt.nodes.new('ShaderNodeTexImage')
    t.image = img
    t.extension = 'REPEAT'
    t.label = label
    uv = nt.nodes.new('ShaderNodeTexCoord')
    m = nt.nodes.new('ShaderNodeMapping')
    m.inputs['Scale'].default_value = (scale, scale, 1)
    nt.links.new(uv.outputs['Object'], m.inputs['Vector'])
    nt.links.new(m.outputs['Vector'], t.inputs['Vector'])
    return t

def principled(nt):
    for node in nt.nodes:
        if node.type == 'BSDF_PRINCIPLED':
            return node
    return nt.nodes.new('ShaderNodeBsdfPrincipled')

def mat(name, color, rough=0.85, tex=None, tex_scale=2.0, normal=None, rough_tex=None,
        transmission=0.0, ior=1.45, metal=0.0, normal_strength=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = principled(nt)
    bsdf.inputs['Base Color'].default_value = (*color, 1.0)
    bsdf.inputs['Roughness'].default_value = rough
    bsdf.inputs['Transmission Weight'].default_value = transmission
    bsdf.inputs['Metallic'].default_value = metal
    bsdf.inputs['IOR'].default_value = ior
    if tex:
        t = tex_node(nt, tex, 'Color', tex_scale)
        nt.links.new(t.outputs['Color'], bsdf.inputs['Base Color'])
    if rough_tex:
        r = tex_node(nt, rough_tex, 'Rough', tex_scale, 'Non-Color')
        nt.links.new(r.outputs['Color'], bsdf.inputs['Roughness'])
    if normal:
        n_img = tex_node(nt, normal, 'Normal', tex_scale, 'Non-Color')
        n_map = nt.nodes.new('ShaderNodeNormalMap')
        n_map.inputs['Strength'].default_value = normal_strength
        nt.links.new(n_img.outputs['Color'], n_map.inputs['Color'])
        nt.links.new(n_map.outputs['Normal'], bsdf.inputs['Normal'])
    return m

mat_wall = mat('Wall', style['wall'], 0.66 if NEO else 0.9, tex_base + '_Color.jpg', 0.55,
               tex_base + '_NormalGL.jpg', tex_base + '_Roughness.jpg', normal_strength=0.4 if NEO else 1.0)
mat_roof = mat('Roof', style['roof'], 0.78 if NEO else 0.7, tile_tex + '_Color.jpg', 0.9,
               tile_tex + '_NormalGL.jpg', tile_tex + '_Roughness.jpg')
mat_glass = mat('Glass', (0.86, 0.93, 0.97), 0.06, transmission=1.0)
mat_frame = mat('Frame', (0.06, 0.065, 0.075) if NEO else (0.13, 0.13, 0.15), 0.35 if NEO else 0.45, metal=0.55 if NEO else 0.0)
mat_trim = mat('Trim', (0.17, 0.17, 0.19), 0.5)
mat_wood = mat('Wood', (0.24, 0.15, 0.09) if NEO else (0.38, 0.26, 0.16), 0.55)
mat_brass = mat('Brass', (0.66, 0.52, 0.30), 0.32, metal=0.85)
mat_pave = mat('Pave', (0.55, 0.56, 0.60), 0.9, tile_tex + '_Color.jpg', 0.6,
               tile_tex + '_NormalGL.jpg', tile_tex + '_Roughness.jpg')
mat_wall_c = mat('CourtWall', style['wall'], 0.9, tex_base + '_Color.jpg', 0.5,
                 tex_base + '_NormalGL.jpg', tex_base + '_Roughness.jpg')
mat_bark = mat('Bark', (0.30, 0.22, 0.14), 0.95)
mat_leaf1 = mat('Leaf1', (0.13, 0.26, 0.10), 1.0)
mat_leaf2 = mat('Leaf2', (0.20, 0.34, 0.12), 1.0)
mat_bamboo = mat('Bamboo', (0.30, 0.42, 0.20), 0.7)
mat_rock = mat('Rock', (0.52, 0.53, 0.52), 0.9)

m_grass = bpy.data.materials.new('Grass')
m_grass.use_nodes = True
gnt = m_grass.node_tree
g_bsdf = principled(gnt)
g_bsdf.inputs['Roughness'].default_value = 1.0
g_noise = gnt.nodes.new('ShaderNodeTexNoise')
g_noise.inputs['Scale'].default_value = 220.0
g_ramp = gnt.nodes.new('ShaderNodeValToRGB')
g_ramp.color_ramp.elements[0].color = (0.10, 0.20, 0.07, 1.0)
g_ramp.color_ramp.elements[1].color = (0.22, 0.36, 0.13, 1.0)
gnt.links.new(g_noise.outputs['Fac'], g_ramp.inputs['Fac'])
gnt.links.new(g_ramp.outputs['Color'], g_bsdf.inputs['Base Color'])
mat_grass = m_grass

def box(name, sx, sy, sz, x, y, z, material, rz=0.0, rx=0.0, ry=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(x, y, z))
    o = bpy.context.object
    o.name = name
    o.scale = (sx, sy, sz)
    o.rotation_euler = (rx, ry, rz)
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.select_set(False)
    if material:
        o.data.materials.append(material)
    return o

def local_box(name, ox, oy, ang, lx, ly, zc, sx, sy, sz, mat_):
    px = ox + lx * math.cos(ang) - ly * math.sin(ang)
    py = oy + lx * math.sin(ang) + ly * math.cos(ang)
    return box(name, sx, sy, sz, px, py, zc, mat_, ang)

FLOOR_H = float(MODEL.get('floor_h') or 3.0)
LEVELS = MODEL.get('levels') or []
FLOORS = len(LEVELS) or 1
TOTAL_H = FLOORS * FLOOR_H

def tree(tx, ty, s, leaf):
    # 树干：三段微弯的锥台（有收分）
    x0, y0, z0 = tx, ty, 0.0
    for i, (r0, r1, h) in enumerate(((0.16, 0.12, 1.05), (0.12, 0.09, 0.95), (0.09, 0.06, 0.85))):
        bpy.ops.mesh.primitive_cone_add(vertices=10, radius1=r0 * s, radius2=r1 * s, depth=h * s,
                                        location=(x0, y0, z0 + h * s / 2))
        tr = bpy.context.object
        tr.name = 'Trunk%d' % i
        tr.data.materials.append(mat_bark)
        x0 += 0.07 * s
        y0 += 0.03 * s
        z0 += h * s
    # 主枝
    for (bx, by, bz, rz, rx) in ((0.3, 0.35, 1.95, 0.55, 0.2), (-0.35, -0.3, 1.85, -0.55, -0.2)):
        bpy.ops.mesh.primitive_cylinder_add(vertices=7, radius=0.05 * s, depth=0.95 * s,
                                            location=(tx + bx * s, ty + by * s, bz * s))
        br = bpy.context.object
        br.name = 'Branch'
        br.rotation_euler = (rx, 0, rz)
        br.data.materials.append(mat_bark)
    # 树冠：多团大小不一的叶团（深/浅两级绿）
    blobs = (
        (0.0, 0.0, 2.6, 0.92, 0), (0.62, 0.18, 2.4, 0.7, 1), (-0.6, 0.25, 2.35, 0.68, 0),
        (0.2, -0.62, 2.3, 0.64, 1), (-0.25, -0.35, 2.45, 0.58, 0), (0.35, 0.3, 3.05, 0.53, 1),
        (-0.45, -0.15, 3.0, 0.5, 0), (0.05, -0.1, 3.35, 0.44, 1), (0.75, -0.35, 2.8, 0.4, 0),
        (-0.7, 0.5, 2.75, 0.39, 1), (0.1, 0.55, 2.9, 0.42, 0),
    )
    leaves = (leaf, mat_leaf2 if leaf is mat_leaf1 else mat_leaf1)
    for i, (bx, by, bz, r, li) in enumerate(blobs):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=r * s,
                                             location=(tx + bx * s, ty + by * s, bz * s))
        cr = bpy.context.object
        cr.name = 'Crown%d' % i
        cr.scale.z = 0.82
        cr.data.materials.append(leaves[li])

if MODEL.get('measured'):
    data = MODEL['measured']
    # The old square floor texture is unsuitable for roof tiles. Ribs and paving seams are actual geometry.
    chalk = mat('Limewash',style['wall'],.86)
    mats = dict(wall=chalk,frame=mat_frame,glass=mat_glass,stone=mat('Limestone',tuple(style.get('stone',(0.55,.51,.45)))),
                roof=mat('Slate',tuple(c*.29 for c in style['roof']),.73),trim=mat('Charcoal',tuple(style.get('trim',(.09,.09,.092)))),
                wood=mat_wood,brass=mat_brass,court=chalk,pave=mat('Stone',(.31,.31,.3)),
                grass=mat_grass,tile=mat('Ribs',(.105,.10,.098)),leaf=mat_leaf1,sage=mat_leaf2)
    sun_obj.rotation_euler = Vector((-.38,.48,-.65)).to_track_quat('-Z','Y').to_euler()
    sun.angle = math.radians(5)
    bg.inputs['Strength'].default_value = .21 if NEO else .33
    angle = math.radians(data['angle'])
    ca, sa = math.cos(angle), math.sin(angle)
    if NEO:
        sun.energy = 1.25
        # Preview lights use the net room centres, in the same frame as the facade.
        for u,v,z in data.get('lights',[])[:48]:
            lamp=bpy.data.lights.new('WarmInterior','POINT')
            lamp.color=(1.,.54,.24)
            lamp.energy=220.
            lamp.shadow_soft_size=.36
            light=bpy.data.objects.new('WarmInterior',lamp)
            light.location=(u*ca-v*sa,u*sa+v*ca,z)
            sc.collection.objects.link(light)
    TOTAL_H = float(data['eave'])
    cx = cyy = 0.
    box('Terrain', max(260,data['site_span']*2),max(260,data['site_span']*2),.04,0,0,-.081,mat_grass)
    for g in data['meshes']:
        if g['name'] in ('TimberScreen','NeoEave') and not (NEO or MODEL.get('style') in ('suzhou','zhedong','xinjie')):
            continue
        name = 'L%d_%s' % (int(g['level'])+1,g['name'])
        mesh = bpy.data.meshes.new(name)
        verts = [(x*ca-y*sa,x*sa+y*ca,z) for x,y,z in g['v']]
        if not all(len(f)==3 and all(type(i) is int and 0<=i<len(verts) for i in f) for f in g['f']):
            raise ValueError('Invalid mesh index')
        mesh.from_pydata(verts, [], g['f'])
        mesh.update()
        obj = bpy.data.objects.new(name,mesh)
        sc.collection.objects.link(obj)
        mesh.materials.append(mats[g['mat']])
    for x,y,s in data['trees']:
        tree(x*ca-y*sa,x*sa+y*ca,s,mat_leaf1)
else:
    # ---------- 院落地坪与草地 ----------
    site = MODEL.get('site') or []
    box('Grass', 260, 260, 0.05, 0, 0, -0.10, mat_grass)
    if len(site) >= 3:
        verts = [Vector((x, y, 0.02)) for x, y in site]
        tris = tessellate_polygon([verts])
        mesh = bpy.data.meshes.new('Pave')
        mesh.from_pydata([(v.x, v.y, v.z) for v in verts], [], [list(t) for t in tris])
        mesh.update()
        pave = bpy.data.objects.new('Pave', mesh)
        sc.collection.objects.link(pave)
        pave.data.materials.append(mat_pave)
        for g in MODEL.get('fence',[]):
            mesh=bpy.data.meshes.new('Boundary')
            if not all(len(f)==3 and all(type(i) is int and 0<=i<len(g['v']) for i in f) for f in g['f']):
                raise ValueError('Invalid fence index')
            mesh.from_pydata(g['v'],[],g['f'])
            mesh.update()
            obj=bpy.data.objects.new('Boundary',mesh)
            sc.collection.objects.link(obj)
            mesh.materials.append({'frame': mat_frame, 'wood': mat_wood}.get(g.get('mat'), mat_wall_c))

    # ---------- 墙体与门窗（真实墙段 + 真实洞口） ----------
    def make_window(ox, oy, ang, z0, sill, head, w):
        h = head - sill
        t = 0.04 if NEO else 0.07
        local_box('Glass', ox, oy, ang, 0.0, 0.0, z0 + sill + h / 2, w - 0.12, 0.02, h - 0.10, mat_glass)
        local_box('WF', ox, oy, ang, -(w / 2 - t / 2), 0.0, z0 + sill + h / 2, t, 0.16, h, mat_frame)
        local_box('WF', ox, oy, ang, (w / 2 - t / 2), 0.0, z0 + sill + h / 2, t, 0.16, h, mat_frame)
        local_box('WF', ox, oy, ang, 0.0, 0.0, z0 + sill + h - t / 2, w, 0.16, t, mat_frame)
        local_box('WF', ox, oy, ang, 0.0, 0.0, z0 + sill + t / 2, w, 0.16, t, mat_frame)
        local_box('WM', ox, oy, ang, 0.0, 0.0, z0 + sill + h / 2, 0.04, 0.10, h - 2 * t, mat_frame)
        if not NEO:
            local_box('WM', ox, oy, ang, 0.0, 0.0, z0 + sill + h * 0.62, w - 2 * t, 0.10, 0.04, mat_frame)
        local_box('WSill', ox, oy, ang, 0.0, 0.02, z0 + sill - 0.03, w + 0.16, 0.24, 0.06, mat_trim)
        if sill < .9 - 1e-6:
            local_box('WGuardRail', ox, oy, ang, 0.0, -0.10, z0 + 1.10, w - .06, .035, .045, mat_frame)
            for fx in (-w / 2 + .05, -w / 6, w / 6, w / 2 - .05):
                local_box('WGuardPost', ox, oy, ang, fx, -0.10, z0 + .55, .025, .025, 1.10, mat_frame)

    def make_door(ox, oy, ang, z0, head, w):
        t = 0.04 if NEO else 0.06
        local_box('DF', ox, oy, ang, -(w / 2 - t / 2), 0.0, z0 + head / 2, t, 0.16, head, mat_frame)
        local_box('DF', ox, oy, ang, (w / 2 - t / 2), 0.0, z0 + head / 2, t, 0.16, head, mat_frame)
        local_box('DF', ox, oy, ang, 0.0, 0.0, z0 + head - t / 2, w, 0.16, t, mat_frame)
        local_box('Door', ox, oy, ang, 0.0, 0.0, z0 + (head - 0.1) / 2, w - 0.18, 0.05, head - 0.12, mat_wood)
        if NEO:
            local_box('DoorH', ox, oy, ang, w / 2 - 0.14, 0.05, z0 + 1.0, 0.03, 0.05, 0.9, mat_brass)
        else:
            local_box('DoorH', ox, oy, ang, w / 2 - 0.16, 0.05, z0 + 1.0, 0.04, 0.05, 0.14, mat_frame)
        local_box('Step', ox, oy, ang, 0.0, 0.14, z0 + 0.03, w + 0.1, 0.3, 0.06, mat_trim)

    def walls_and_openings():
        for fi, lv in enumerate(LEVELS):
            z0 = fi * FLOOR_H
            ops = []
            for d in lv.get('doors') or []:
                ops.append({'x': d['x'], 'y': d['y'], 'w': d.get('w') or 0.9, 'sill': 0.0,
                            'head': d.get('head') or 2.1, 'kind': 'door', 'placed': False})
            for wd in lv.get('windows') or []:
                ops.append({'x': wd['x'], 'y': wd['y'], 'w': wd.get('w') or 1.5,
                            'sill': wd.get('sill') or 0.9, 'head': wd.get('head') or 2.1,
                            'kind': 'window', 'placed': False})
            inner_walls = lv.get('walls') or []
            outer = lv.get('outline') or []
            walls = []
            # 外墙：沿每层外轮廓逐边（墙心内退 0.15，厚 0.3）
            if len(outer) >= 3:
                gx = sum(p[0] for p in outer) / len(outer)
                gy = sum(p[1] for p in outer) / len(outer)
                for i in range(len(outer)):
                    ax, ay = outer[i]
                    bx, by = outer[(i + 1) % len(outer)]
                    dx, dy = bx - ax, by - ay
                    Lw = math.hypot(dx, dy)
                    if Lw < 0.4:
                        continue
                    nx, ny = -dy / Lw, dx / Lw
                    mx, my = (ax + bx) / 2, (ay + by) / 2
                    if (gx - mx) * nx + (gy - my) * ny < 0:
                        nx, ny = -nx, -ny
                    walls.append((ax + nx * 0.15, ay + ny * 0.15, bx + nx * 0.15, by + ny * 0.15))
            walls.extend(inner_walls)
            # 每个洞口只归属到最近的一段墙（避免转角处被两段墙重复开洞/重复放窗）
            assign = [[] for _ in walls]
            for op in ops:
                best = None
                for wi, (x1, y1, x2, y2) in enumerate(walls):
                    dx, dy = x2 - x1, y2 - y1
                    Lw = math.hypot(dx, dy)
                    if Lw < 0.25:
                        continue
                    ux, uy = dx / Lw, dy / Lw
                    t = (op['x'] - x1) * ux + (op['y'] - y1) * uy
                    if t < -0.1 or t > Lw + 0.1:
                        continue
                    px, py = x1 + ux * t, y1 + uy * t
                    dist = math.hypot(op['x'] - px, op['y'] - py)
                    if dist > 0.35:
                        continue
                    if best is None or dist < best[0]:
                        best = (dist, wi)
                if best is not None:
                    assign[best[1]].append(op)
            for wi, (x1, y1, x2, y2) in enumerate(walls):
                dx, dy = x2 - x1, y2 - y1
                L = math.hypot(dx, dy)
                if L < 0.25:
                    continue
                ux, uy = dx / L, dy / L
                ang = math.atan2(dy, dx)
                cuts = []
                for op in assign[wi]:
                    t = (op['x'] - x1) * ux + (op['y'] - y1) * uy
                    a = max(0.0, t - op['w'] / 2)
                    b = min(L, t + op['w'] / 2)
                    if b - a < 0.2:
                        continue
                    cuts.append((a, b, op))
                    op['placed'] = True
                cuts.sort(key=lambda c: c[0])
                prev = 0.0
                for a, b, op in cuts:
                    if a > prev + 0.02:
                        piece = (prev + a) / 2
                        box('Wall', a - prev, 0.24, FLOOR_H,
                            x1 + ux * piece, y1 + uy * piece, z0 + FLOOR_H / 2, mat_wall, ang)
                    prev = max(prev, b)
                if prev < L - 0.02:
                    piece = (prev + L) / 2
                    box('Wall', L - prev, 0.24, FLOOR_H,
                        x1 + ux * piece, y1 + uy * piece, z0 + FLOOR_H / 2, mat_wall, ang)
                for a, b, op in cuts:
                    cxw = x1 + ux * (a + b) / 2
                    cyw = y1 + uy * (a + b) / 2
                    w = b - a
                    sill = op['sill'] if op['kind'] == 'window' else 0.0
                    head = min(op['head'], FLOOR_H - 0.05)
                    if sill > 0.04:
                        box('Wall', w, 0.24, sill, cxw, cyw, z0 + sill / 2, mat_wall, ang)
                    if head < FLOOR_H - 0.04:
                        box('Wall', w, 0.24, FLOOR_H - head, cxw, cyw, z0 + (head + FLOOR_H) / 2, mat_wall, ang)
                    if op['kind'] == 'window':
                        make_window(cxw, cyw, ang, z0, sill, head, w)
                    else:
                        make_door(cxw, cyw, ang, z0, head, w)
            for op in ops:
                if op['placed']:
                    continue
                ang = 0.0
                if op['kind'] == 'window':
                    make_window(op['x'], op['y'], ang, z0, op['sill'], min(op['head'], FLOOR_H - 0.05), op['w'])
                else:
                    make_door(op['x'], op['y'], ang, z0, min(op['head'], FLOOR_H - 0.05), op['w'])

    walls_and_openings()

    # ---------- 退台露台玻璃栏板（新中式） ----------
    def _dist_to_poly(x, y, poly):
        best = 1e9
        n = len(poly)
        for i in range(n):
            ax, ay = poly[i]
            bx, by = poly[(i + 1) % n]
            vx, vy = bx - ax, by - ay
            L2 = vx * vx + vy * vy or 1e-9
            t = ((x - ax) * vx + (y - ay) * vy) / L2
            t = max(0.0, min(1.0, t))
            best = min(best, math.hypot(x - (ax + vx * t), y - (ay + vy * t)))
        return best

    for fi, lv in enumerate(LEVELS):
        if fi == 0:
            continue
        cur = lv.get('outline') or []
        prev = (LEVELS[fi - 1].get('outline') or [])
        if len(cur) < 3 or len(prev) < 3:
            continue
        z0 = fi * FLOOR_H
        for i in range(len(cur)):
            ax, ay = cur[i]
            bx, by = cur[(i + 1) % len(cur)]
            mx, my = (ax + bx) / 2, (ay + by) / 2
            if _dist_to_poly(mx, my, prev) <= 0.3:
                continue
            L = math.hypot(bx - ax, by - ay)
            if L < 0.6:
                continue
            ang = math.atan2(by - ay, bx - ax)
            local_box('RailGlass', mx, my, ang, 0.0, 0.0, z0 + 0.03 + 0.475, L - 0.06, 0.02, 0.95, mat_glass)
            local_box('RailTop', mx, my, ang, 0.0, 0.0, z0 + 0.03 + 0.97, L, 0.06, 0.045, mat_frame)
            npost = max(2, int(L / 1.4) + 1)
            for k in range(npost):
                t = k / (npost - 1)
                local_box('RailPost', ax + (bx - ax) * t, ay + (by - ay) * t, ang, 0.0, 0.0,
                          z0 + 0.03 + 0.475, 0.05, 0.05, 0.99, mat_frame)

    # ---------- 楼梯斜坡板 ----------
    for fi, lv in enumerate(LEVELS):
        st = lv.get('stairs')
        if not st or not st.get('flights'):
            continue
        z0 = fi * FLOOR_H
        along_x = (st.get('axis') or 'y') == 'x'
        for fl in st['flights']:
            fx0, fy0, fx1, fy1 = fl
            run = (fx1 - fx0) if along_x else (fy1 - fy0)
            wide = (fy1 - fy0) if along_x else (fx1 - fx0)
            if run < 0.3:
                continue
            rise = 1.6
            Lr = math.hypot(run, rise)
            angr = math.atan2(rise, run)
            cxw, cyw = (fx0 + fx1) / 2, (fy0 + fy1) / 2
            if along_x:
                ramp = box('Ramp', Lr, wide, 0.12, cxw, cyw, z0 + rise / 2 + 0.45, mat_wood, 0.0, 0.0, -angr)
            else:
                ramp = box('Ramp', wide, Lr, 0.12, cxw, cyw, z0 + rise / 2 + 0.45, mat_wood, 0.0, angr, 0.0)

    # ---------- 附楼（主楼+附楼） ----------
    for an in (MODEL.get('annexes') or []):
        pts = an.get('outline') or []
        if len(pts) < 3:
            continue
        axs = [p[0] for p in pts]
        ays = [p[1] for p in pts]
        ax0, ax1, ay0, ay1 = min(axs), max(axs), min(ays), max(ays)
        aw, ad = ax1 - ax0, ay1 - ay0
        acx, acy = (ax0 + ax1) / 2, (ay0 + ay1) / 2
        ah = FLOOR_H * (an.get('floors') or 1)
        box('Annex', aw, ad, ah, acx, acy, ah / 2, mat_wall)
        box('AnnexRoof', aw + 0.5, ad + 0.5, 0.18, acx, acy, ah + 0.09, mat_roof)

    # ---------- 屋顶（坡屋顶棱柱 + 瓦垄 + 屋脊 + 封檐） ----------
    pts = (MODEL.get('footprint') or []) + (site or [])
    if pts:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        # 房屋范围取前 N 点（footprint 优先）
        fp = MODEL.get('footprint') or []
        if fp:
            xs = [p[0] for p in fp]
            ys = [p[1] for p in fp]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    else:
        x0, x1, y0, y1 = -4, 4, -4.5, 4.5
    # 露台不盖顶：屋面范围只取顶层封闭房间（roof_plan），露台带内孤立封闭房间另做平屋面
    roof_plan = MODEL.get('roof_plan') or {}
    roof_extras = list(roof_plan.get('extras') or [])
    if roof_plan.get('main'):
        x0, y0, x1, y1 = (float(v) for v in roof_plan['main'])
    cx, cyy = (x0 + x1) / 2, (y0 + y1) / 2
    w, d = x1 - x0, y1 - y0
    eave = 0.65
    eave_m, ridge_m = MODEL.get('eave_m'), MODEL.get('ridge_m')
    if eave_m and ridge_m and float(ridge_m) > float(eave_m) + 0.01:
        rh = max(0.8, min(4.5, float(ridge_m) - float(eave_m)))
    else:
        rh = max(1.5, min(2.6, w * 0.22))
    roof_type = MODEL.get('roof') or 'gable'
    wall_top = TOTAL_H
    if roof_type == 'gable':
        for side in (-1, 1):
            run = d / 2 + eave
            Ls = math.hypot(run, rh)
            angs = math.atan2(rh, run)
            sy = cyy + side * run / 2
            sz = wall_top + rh / 2
            # 硬山顶：屋面两端与山墙平齐，不向山墙外挑
            slab = box('RoofSlab', w, Ls, 0.14, cx, sy, sz, mat_roof)
            slab.rotation_euler = (-side * angs, 0, 0)
            # 瓦垄
            rib_step = 0.62 if NEO else 0.30
            n = max(4, int(w / rib_step))
            spacing = w / n
            dirv = Vector((0, side * run, -rh)).normalized()
            normal = Vector((0, side * rh, run)).normalized()
            for k in range(n):
                tx = x0 + spacing * (k + 0.5)
                bpy.ops.mesh.primitive_cylinder_add(radius=0.042 if NEO else 0.055, depth=Ls, location=(tx, sy, sz))
                cyl = bpy.context.object
                cyl.name = 'TileRib'
                cyl.rotation_euler = dirv.to_track_quat('Z', 'Y').to_euler()
                cyl.location = Vector((tx, sy, sz)) + normal * 0.08
                cyl.data.materials.append(mat_roof)
            box('Fascia', w, 0.06, 0.18, cx, cyy + side * (d / 2 + eave), wall_top - 0.02, mat_trim)
        # 山墙三角填充
        def gable(name, x, y0_, y1_, z0_, zr):
            t = 0.08
            verts = [(x - t / 2, y0_, z0_), (x - t / 2, y1_, z0_), (x - t / 2, (y0_ + y1_) / 2, zr),
                     (x + t / 2, y0_, z0_), (x + t / 2, y1_, z0_), (x + t / 2, (y0_ + y1_) / 2, zr)]
            faces = [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)]
            mesh = bpy.data.meshes.new(name)
            mesh.from_pydata(verts, [], faces)
            mesh.update()
            obj = bpy.data.objects.new(name, mesh)
            sc.collection.objects.link(obj)
            obj.data.materials.append(mat_wall)
        # 硬山：山墙略高出屋面（女儿墙），屋面边缘收在山墙里面
        gable('GableW', x0 + 0.02, y0, y1, wall_top - 0.02, wall_top + rh + 0.18)
        gable('GableE', x1 - 0.02, y0, y1, wall_top - 0.02, wall_top + rh + 0.18)
        box('Ridge', w, 0.14 if NEO else 0.20, 0.10 if NEO else 0.14, cx, cyy, wall_top + rh + 0.03, mat_trim)
    else:
        box('RoofFlat', w + 0.5, d + 0.5, 0.20, cx, cyy, wall_top + 0.10, mat_roof)
    # 露台带内仍封闭的小房间（如家政储藏）：小平屋面收顶
    for rect in roof_extras:
        ew, ed = float(rect[2]) - float(rect[0]), float(rect[3]) - float(rect[1])
        if ew > 0.1 and ed > 0.1:
            box('RoofAux', ew + 0.12, ed + 0.12, 0.18,
                (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2, wall_top + 0.09, mat_roof)

# ---------- 相机 ----------
look = Vector((cx, cyy, TOTAL_H * (0.36 if MODEL.get('measured') else 0.42)))
bpy.ops.object.empty_add(location=look)
target = bpy.context.object
target.name = 'CamTarget'
cam_pos = look + Vector((math.sin(AZIM), (-1 if MODEL.get('measured') else 1)*math.cos(AZIM), 0.0)) * math.cos(ELEV) * CAM_DIST
cam_pos.z = look.z + math.sin(ELEV) * CAM_DIST
bpy.ops.object.camera_add(location=cam_pos)
cam_obj = bpy.context.object
sc.camera = cam_obj
cam_obj.rotation_euler = (look - cam_obj.location).to_track_quat('-Z', 'Y').to_euler()
cam_obj.data.lens = 35

# save_render writes the literal filename without template expansion.
bpy.ops.render.render(write_still=False)
bpy.data.images["Render Result"].save_render(filepath=PNG_PATH, scene=sc)
print('BLENDER_RENDER_DONE')
if OUT_GLB:
    bpy.ops.export_scene.gltf(filepath=OUT_GLB, export_format='GLB', export_apply=True,
                              export_image_format='JPEG', export_yup=True)
    print('GLB_EXPORT_DONE')
'''


def build_model_script(scene: dict, out_png: str, out_glb: str = '') -> str:
    """真实模型模式：用 3D 页解析出的真实墙/门窗/院落/屋顶生成 Blender 场景。"""
    model = scene.get('model') or {}
    courtyard = scene.get('courtyard') or {}
    if courtyard:
        # Apply the current 3D-page wall height/form to the model that feeds Blender.
        # The browser sends mesh boxes in the same local frame as the selected source.
        model = json.loads(json.dumps(model, ensure_ascii=False))
        form = courtyard.get('form')
        try:
            wall_scale = float(courtyard.get('wall_scale') or 0)
        except (TypeError, ValueError):
            wall_scale = 0.0
        fence_meshes = []
        for group in courtyard.get('fence_meshes') or []:
            if not isinstance(group, dict) or not group.get('v') or not group.get('f'):
                continue
            fence_meshes.append({'level': -1, 'name': group.get('name') or 'CourtyardFence',
                                 'mat': group.get('mat') or 'wood',
                                 'v': group['v'], 'f': group['f']})
        wall_roles = {'Boundary', 'Coping', 'GateCheek', 'GateCap'}
        if model.get('measured'):
            measured = model['measured']
            meshes = list(measured.get('meshes') or [])
            if form == 'fence' and fence_meshes:
                measured['meshes'] = [g for g in meshes if g.get('name') not in wall_roles] + fence_meshes
            elif wall_scale > 0:
                scaled = []
                for group in meshes:
                    if group.get('name') in wall_roles:
                        group = {**group, 'v': [[x, y, z * wall_scale] for x, y, z in group['v']]}
                    scaled.append(group)
                measured['meshes'] = scaled
        else:
            fences = list(model.get('fence') or [])
            if form == 'fence' and fence_meshes:
                model['fence'] = fence_meshes
            elif wall_scale > 0:
                model['fence'] = [{**g, 'v': [[x, y, z * wall_scale] for x, y, z in g['v']]}
                                  for g in fences]
    cam = scene.get('cam') or {}
    neo = (model.get('style') or scene.get('style')) == 'xinzhongshi'
    replacements = {
        '$$MODEL$$': repr(json.dumps(model, ensure_ascii=False)),
        '$$STYLE$$': (model.get('style') or scene.get('style')) if (model.get('style') or scene.get('style')) in (*STYLES, 'xinzhongshi') else 'xinjie',
        '$$EXPOSURE$$': _f(float(scene['exposure']) if scene.get('exposure') is not None else (-0.15 if neo else -1.0)),
        '$$SUN_ENERGY$$': _f(float(scene.get('sun_energy') or (3.2 if neo else 1.4))),
        '$$SUN_ELEV$$': _f(float(scene.get('sun_elev_deg') or 30)),
        '$$SKY_ALT$$': _f(float(scene.get('sky_altitude') or 120)),
        '$$AZIM$$': _f(math.radians(float(cam.get('azim', 40)))),
        '$$ELEV$$': _f(math.radians(float(cam.get('elev') or 12))),
        '$$CAM_DIST$$': _f(float(cam.get('dist') or max(28.0, float(scene.get('yard_d') or 28) * 1.6))),
        '$$OUT_PNG$$': repr(str(out_png)),
        '$$OUT_GLB$$': repr(str(out_glb)),
        '$$TEXDIR$$': repr(str(TEXTURE_DIR).replace('\\', '/')),
        '$$SAMPLES$$': str(max(8, min(2048, int(scene.get('samples') or 96)))),
        '$$RES_X$$': str(max(320, min(4096, int(scene.get('resolution_x') or 1440)))),
        '$$RES_Y$$': str(max(240, min(4096, int(scene.get('resolution_y') or 900)))),
    }
    script = _MODEL_SCRIPT
    for key, value in replacements.items():
        script = script.replace(key, value)
    return script


def render(scene: dict, timeout: int = 420) -> dict:
    """同步渲染（流水线内部使用，仍经同一队列）。返回 {ok, url, glb_url, error}。"""
    rid = submit_render(scene, timeout)
    while True:
        st = render_status(rid)
        if st['status'] in ('done', 'failed'):
            return {'ok': st['status'] == 'done', 'url': st['url'],
                    'glb_url': st['glb_url'], 'error': st['error']}
        time.sleep(1.0)


# ---------- 渲染队列：单工作线程串行，保证同时只有一个 Blender 进程 ----------
_RENDER_QUEUE = queue.Queue()
_RENDER_STATUS = {}
_queue_started = False


def _ensure_worker():
    global _queue_started
    if not _queue_started:
        _queue_started = True
        threading.Thread(target=_render_worker, daemon=True, name='blender-render-worker').start()


def _render_worker():
    while True:
        rid = _RENDER_QUEUE.get()
        try:
            _run_render(rid)
        finally:
            _RENDER_QUEUE.task_done()


def _run_render(rid: str):
    scene = _RENDER_STATUS[rid]['scene']
    _RENDER_STATUS[rid]['status'] = 'running'
    _RENDER_STATUS[rid]['started_at'] = time.time()
    png = RENDER_OUT / f'{rid}.png'
    glb = RENDER_OUT / f'{rid}.glb'
    export_glb = scene.get('export_glb', True) is not False
    blender = BLENDER_EXE if (BLENDER_EXE and Path(BLENDER_EXE).is_file()) else _find_blender()
    if not blender or not Path(blender).is_file():
        _RENDER_STATUS[rid].update(
            status='failed',
            error='未找到 Blender 可执行文件：请安装 Blender（4.4+ / 5.x），或设置环境变量 BLENDER_EXE 指向 blender.exe。')
        return
    glb_target = str(glb) if export_glb else ''
    script = (build_model_script(scene, str(png), glb_target) if scene.get('model')
              else build_script(scene, str(png), glb_target))
    with tempfile.NamedTemporaryFile('w', suffix='.py', delete=False, encoding='utf-8') as f:
        f.write(script)
        script_path = f.name
    try:
        try:
            proc = subprocess.run(
                [blender, '-b', '--python', script_path],
                capture_output=True, text=True, timeout=scene.get('_timeout', 420),
                encoding='utf-8', errors='replace')
            ok = png.is_file() and 'BLENDER_RENDER_DONE' in (proc.stdout or '')
            glb_ok = export_glb and glb.is_file() and 'GLB_EXPORT_DONE' in (proc.stdout or '')
            _RENDER_STATUS[rid].update(
                status='done' if ok else 'failed',
                url=f'/renders/{rid}.png' if ok else None,
                glb_url=f'/renders/{rid}.glb' if glb_ok else None,
                error=None if ok else (proc.stderr or proc.stdout)[-800:])
        except subprocess.TimeoutExpired:
            _RENDER_STATUS[rid].update(status='failed', error='渲染超时。')
        except OSError as error:
            _RENDER_STATUS[rid].update(status='failed', error=f'无法启动 Blender：{error}')
    finally:
        Path(script_path).unlink(missing_ok=True)
        _RENDER_STATUS[rid].pop('scene', None)


def submit_render(scene: dict, timeout: int = 420) -> str:
    """提交渲染任务，返回渲染 ID；经单工作线程排队。"""
    RENDER_OUT.mkdir(parents=True, exist_ok=True)
    rid = uuid.uuid4().hex
    _RENDER_STATUS[rid] = {'id': rid, 'status': 'queued', 'url': None, 'glb_url': None,
                           'error': None, 'scene': dict(scene, _timeout=timeout),
                           'queued_at': time.time()}
    _ensure_worker()
    _RENDER_QUEUE.put(rid)
    return rid


def render_status(rid: str) -> dict:
    st = _RENDER_STATUS.get(rid)
    if not st:
        return {'id': rid, 'status': 'unknown', 'error': '没有这个渲染任务。'}
    return {k: st[k] for k in ('id', 'status', 'url', 'glb_url', 'error')}
