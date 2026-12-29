# SPDX-License-Identifier: MIT
"""Operators, service client and panel for Farmhouse Plan Tools (Blender add-on)."""

import json
import math
import os
import tempfile
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import bmesh
from mathutils import Vector
import bpy
from bpy.props import BoolProperty, EnumProperty, PointerProperty, StringProperty
from bpy.types import Operator, Panel, PropertyGroup

DEFAULT_SERVICE_URL = "http://127.0.0.1:8771"
DOCS_URL = "https://uhu-523.github.io/farmhouse-plan-to-render/"

STYLE_ITEMS = [
    ("original", "原图风貌", "使用 PDF 自身记录的原始建筑风貌"),
    ("xinzhongshi", "新中式 · 浅墙深框", "浅墙、深色窗框、简洁屋面"),
    ("xinjie", "江南 · 木构披檐", "江南民居、木构、披檐"),
    ("zhedong", "浙东 · 青砖灰瓦", "青砖墙、灰瓦"),
    ("modern", "现代 · 浅灰真石漆", "浅灰墙体、现代线条"),
    ("minnan", "闽南式 · 红砖白石燕尾脊", "红砖、白石、燕尾脊"),
    ("huizhou", "徽派 · 粉墙黛瓦马头墙", "粉墙、黛瓦、马头墙"),
    ("suzhou", "苏式园林 · 粉墙黛瓦", "粉墙黛瓦、园林元素"),
    ("european", "欧式 · 石材线脚与拱窗", "石材线脚、拱窗"),
]

VIEW_ITEMS = [
    ("southeast", "东南主视角", "默认主视角"),
    ("aerial", "鸟瞰", "从上方看整院"),
    ("south", "正南立面", "正南向立面"),
    ("west", "西侧人视", "西侧人视点"),
    ("southwest", "西南鸟瞰", "西南向俯视"),
]

QUALITY_ITEMS = [
    ("draft", "快速 960×600 · 32 采样", "适合检查构图"),
    ("standard", "标准 1440×900 · 96 采样", "推荐出图质量，耗时更长"),
    ("high", "高清 1920×1200 · 192 采样", "细节最多，耗时最长"),
]

STYLE_PALETTES = {
    "xinzhongshi": {"wall": (0.94, 0.92, 0.88), "roof": (0.20, 0.21, 0.23),
                    "stone": (0.72, 0.70, 0.67), "trim": (0.08, 0.08, 0.085)},
    "xinjie": {"wall": (0.96, 0.94, 0.90), "roof": (0.16, 0.17, 0.20),
               "stone": (0.55, 0.51, 0.45), "trim": (0.09, 0.09, 0.092)},
    "zhedong": {"wall": (0.45, 0.47, 0.51), "roof": (0.18, 0.20, 0.24),
                "stone": (0.55, 0.51, 0.45), "trim": (0.09, 0.09, 0.092)},
    "modern": {"wall": (0.83, 0.85, 0.87), "roof": (0.21, 0.24, 0.28),
               "stone": (0.55, 0.51, 0.45), "trim": (0.09, 0.09, 0.092)},
    "minnan": {"wall": (0.61, 0.29, 0.22), "roof": (0.60, 0.27, 0.21),
               "stone": (0.86, 0.82, 0.74), "trim": (0.86, 0.82, 0.74)},
    "huizhou": {"wall": (0.95, 0.94, 0.91), "roof": (0.55, 0.58, 0.62),
                "stone": (0.72, 0.70, 0.67), "trim": (0.08, 0.08, 0.085)},
    "suzhou": {"wall": (0.95, 0.94, 0.91), "roof": (0.56, 0.59, 0.62),
               "stone": (0.68, 0.68, 0.66), "trim": (0.08, 0.085, 0.09)},
    "european": {"wall": (0.91, 0.87, 0.81), "roof": (0.66, 0.70, 0.75),
                 "stone": (0.86, 0.82, 0.74), "trim": (0.30, 0.28, 0.25)},
}


class ServiceError(RuntimeError):
    """A user-facing error from the local Farmhouse service."""


# ---------------------------------------------------------------------------
# Local service client
# ---------------------------------------------------------------------------

def _base_url(settings):
    url = (settings.service_url or "").strip().rstrip("/")
    if not url:
        raise ServiceError("请先在插件面板填写本地服务地址，例如 http://127.0.0.1:8771。")
    if not (url.startswith("http://") or url.startswith("https://")):
        raise ServiceError("服务地址应以 http:// 或 https:// 开头。")
    return url


def _upload_filename(filepath):
    name = os.path.basename(filepath) or "plan.pdf"
    try:
        name.encode("ascii")
    except UnicodeEncodeError:
        return "plan.pdf"
    return name


def _encode_multipart(fields, filepath):
    boundary = "----FarmhouseAddon" + uuid.uuid4().hex
    chunks = []
    for key, value in fields:
        text = (f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{key}"\r\n\r\n'
                f"{value}\r\n")
        chunks.append(text.encode("utf-8"))
    header = (f"--{boundary}\r\n"
              f'Content-Disposition: form-data; name="file"; filename="{_upload_filename(filepath)}"\r\n'
              "Content-Type: application/pdf\r\n\r\n")
    chunks.append(header.encode("utf-8"))
    chunks.append(Path(filepath).read_bytes())
    chunks.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def _request_json(settings, path, fields=None, filepath=None, timeout=180):
    base = _base_url(settings)
    url = base + path
    headers = {}
    data = None
    method = "GET"
    if filepath is not None:
        data, content_type = _encode_multipart(fields or [], filepath)
        headers["Content-Type"] = content_type
        method = "POST"
    elif fields is not None:
        data = urllib.parse.urlencode(fields).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        method = "POST"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        detail = ""
        try:
            body = error.read()
            payload = json.loads(body.decode("utf-8", "replace"))
            if isinstance(payload, dict):
                detail = str(payload.get("error") or "")
        except Exception:
            pass
        raise ServiceError(detail or f"本地服务返回 HTTP {error.code}。") from None
    except urllib.error.URLError as error:
        reason = getattr(error, "reason", error)
        raise ServiceError(
            f"无法连接本地服务 {base}：{reason}。请先运行 farmhouse-plan-to-render 的 start.cmd，再重试。"
        ) from None
    except (TimeoutError, OSError) as error:
        raise ServiceError(f"连接本地服务失败：{error}。请确认服务已启动。") from None
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ServiceError("本地服务返回了无法解析的数据。") from None
    if not isinstance(payload, dict):
        raise ServiceError("本地服务返回了意外的数据格式。")
    return payload


def _check_health(settings):
    return _request_json(settings, "/api/health", timeout=8)


def _analyze_pdf(settings, filepath):
    return _request_json(settings, "/api/analyze", fields=[], filepath=filepath, timeout=180)


def _fetch_model(settings, filepath, preview_style):
    fields = []
    if preview_style and preview_style != "original":
        fields.append(("preview_style", preview_style))
    return _request_json(settings, "/api/model", fields=fields, filepath=filepath, timeout=180)


def _submit_render(settings, filepath, style, view, quality, remove_furniture):
    fields = [
        ("style", style),
        ("view", view),
        ("quality", quality),
        ("remove_furniture", "1" if remove_furniture else "0"),
        ("export_glb", "0"),
    ]
    return _request_json(settings, "/api/render", fields=fields, filepath=filepath, timeout=180)


def _fetch_render_status(settings, job_id):
    return _request_json(settings, f"/api/render/status/{job_id}", timeout=10)


def _download_png(settings, path):
    if not isinstance(path, str) or not path.startswith("/"):
        raise ServiceError("本地服务没有返回有效的图片地址。")
    base = _base_url(settings)
    try:
        with urllib.request.urlopen(base + path, timeout=120) as response:
            data = response.read()
    except urllib.error.HTTPError as error:
        raise ServiceError(f"下载效果图失败：HTTP {error.code}。") from None
    except urllib.error.URLError as error:
        raise ServiceError(f"下载效果图失败：{getattr(error, 'reason', error)}。") from None
    except (TimeoutError, OSError) as error:
        raise ServiceError(f"下载效果图失败：{error}。") from None
    if not data:
        raise ServiceError("下载到的图片为空。")
    return data


# ---------------------------------------------------------------------------
# Geometry and materials
# ---------------------------------------------------------------------------

def _set_socket(node, names, value):
    for name in names:
        if name in node.inputs:
            node.inputs[name].default_value = value
            return True
    return False


def _material_spec(style_key, material_key):
    palette = STYLE_PALETTES.get(style_key, STYLE_PALETTES["xinjie"])
    key = (material_key or "").lower()
    if key in ("wall", "court"):
        return palette["wall"], 0.90, 0.0, 0.0
    if key == "roof":
        return palette["roof"], 0.72, 0.0, 0.0
    if key == "stone":
        return palette["stone"], 0.85, 0.0, 0.0
    if key == "trim":
        return palette["trim"], 0.50, 0.0, 0.0
    if key == "frame":
        return (0.13, 0.13, 0.15), 0.45, 0.25, 0.0
    if key == "glass":
        return (0.86, 0.93, 0.97), 0.06, 0.0, 0.95
    if key == "wood":
        return (0.38, 0.26, 0.16), 0.55, 0.0, 0.0
    if key == "brass":
        return (0.66, 0.52, 0.30), 0.32, 0.85, 0.0
    if key == "tile":
        return (0.105, 0.10, 0.098), 0.70, 0.0, 0.0
    if key == "grass":
        return (0.20, 0.34, 0.14), 0.95, 0.0, 0.0
    if key == "leaf":
        return (0.13, 0.26, 0.10), 0.95, 0.0, 0.0
    if key == "sage":
        return (0.20, 0.34, 0.12), 0.95, 0.0, 0.0
    if key == "bark":
        return (0.30, 0.22, 0.14), 0.95, 0.0, 0.0
    if key == "pave":
        return (0.55, 0.56, 0.60), 0.90, 0.0, 0.0
    return (0.55, 0.55, 0.55), 0.80, 0.0, 0.0


def _get_material(materials, style_key, material_key):
    key = material_key or "other"
    if key in materials:
        return materials[key]
    name = f"FH_{style_key}_{key}"
    material = bpy.data.materials.get(name)
    if material is None:
        rgb, roughness, metallic, transmission = _material_spec(style_key, key)
        material = bpy.data.materials.new(name)
        material.use_nodes = True
        material.diffuse_color = (*rgb, 0.55 if transmission else 1.0)
        material.roughness = roughness
        material.metallic = metallic
        tree = material.node_tree
        if tree is not None:
            bsdf = next((node for node in tree.nodes if node.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None:
                bsdf = tree.nodes.new("ShaderNodeBsdfPrincipled")
                output = next((node for node in tree.nodes if node.type == "OUTPUT_MATERIAL"), None)
                if output is None:
                    output = tree.nodes.new("ShaderNodeOutputMaterial")
                tree.links.new(bsdf.outputs[0], output.inputs[0])
            _set_socket(bsdf, ("Base Color",), (*rgb, 1.0))
            _set_socket(bsdf, ("Roughness",), roughness)
            _set_socket(bsdf, ("Metallic",), metallic)
            _set_socket(bsdf, ("Transmission Weight", "Transmission"), transmission)
        material["farmhouse_material"] = key
        material["farmhouse_style"] = style_key
    materials[key] = material
    return material


def _new_bmesh_mesh(name, build):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    try:
        build(bm)
        bm.to_mesh(mesh)
    finally:
        bm.free()
    mesh.update()
    return mesh


def _add_tree(collection, root, style_key, materials, tx, ty, size, ca, sa, index):
    trunk_mesh = _new_bmesh_mesh(
        f"FarmhouseTree{index}_Trunk",
        lambda bm: bmesh.ops.create_cone(
            bm, cap_ends=True, cap_tris=True, segments=10,
            radius1=0.16 * size, radius2=0.07 * size, depth=2.85 * size,
        ),
    )
    trunk = bpy.data.objects.new(f"Tree{index}_Trunk", trunk_mesh)
    trunk.location = (tx, ty, 1.425 * size)
    trunk.parent = root
    trunk.data.materials.append(_get_material(materials, style_key, "bark"))
    collection.objects.link(trunk)

    blobs = (
        (0.0, 0.0, 2.60, 0.92, "leaf"),
        (0.62, 0.18, 2.40, 0.70, "sage"),
        (-0.60, 0.25, 2.35, 0.68, "leaf"),
        (0.20, -0.62, 2.30, 0.64, "sage"),
        (0.0, 0.55, 2.90, 0.42, "leaf"),
    )
    for blob_index, (bx, by, bz, radius, material_key) in enumerate(blobs):
        crown_mesh = _new_bmesh_mesh(
            f"FarmhouseTree{index}_Crown{blob_index}",
            lambda bm, radius=radius: bmesh.ops.create_icosphere(
                bm, subdivisions=2, radius=radius * size,
            ),
        )
        crown = bpy.data.objects.new(f"Tree{index}_Crown{blob_index}", crown_mesh)
        crown.location = (
            tx + (bx * ca - by * sa) * size,
            ty + (bx * sa + by * ca) * size,
            bz * size,
        )
        crown.scale.z = 0.82
        crown.parent = root
        crown.data.materials.append(_get_material(materials, style_key, material_key))
        collection.objects.link(crown)


def import_plan_scene(scene, data, pdf_path, include_furniture=True):
    """Create native Blender meshes from the /api/model response."""
    measured = data.get("measured") or {}
    meshes = measured.get("meshes") or []
    if not meshes:
        raise ValueError("该 PDF 没有返回可导入的 3D 网格。请优先使用工作台导出的方案图集 PDF。")

    style_key = str(data.get("style_key") or "xinjie")
    try:
        angle = math.radians(float(measured.get("angle") or 0.0))
    except (TypeError, ValueError):
        angle = 0.0
    ca, sa = math.cos(angle), math.sin(angle)
    try:
        floor_count = int(data.get("floors") or measured.get("floors") or 0)
    except (TypeError, ValueError):
        floor_count = 0
    if floor_count <= 0:
        floor_count = 1

    stem = Path(pdf_path).stem if pdf_path else "plan"
    collection = bpy.data.collections.new(f"Farmhouse · {stem}")
    scene.collection.children.link(collection)
    root = bpy.data.objects.new(f"Farmhouse · {stem}", None)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 1.0
    root["farmhouse_pdf"] = str(pdf_path or "")
    root["farmhouse_style"] = style_key
    collection.objects.link(root)

    level_collections = {}
    materials = {}
    object_count = 0
    face_count = 0
    skipped_faces = 0
    skipped_groups = 0
    used_levels = set()

    def level_label(level):
        if level == -1:
            return "场地与庭院"
        if 0 <= level < floor_count:
            return f"{level + 1} 层"
        if level == floor_count:
            return "屋顶与檐口"
        if level > floor_count:
            return f"屋顶上部 {level - floor_count}"
        return "其他"

    def name_prefix(level):
        if level == -1:
            return "Site"
        if 0 <= level < floor_count:
            return f"L{level + 1}"
        if level == floor_count:
            return "Roof"
        if level > floor_count:
            return f"Roof{level - floor_count}"
        return "Other"

    def level_collection(level):
        if level in level_collections:
            return level_collections[level]
        label = level_label(level)
        child = bpy.data.collections.new(f"{collection.name} · {label}")
        collection.children.link(child)
        level_collections[level] = child
        return child

    for group in meshes:
        name = str(group.get("name") or "Mesh")
        if not include_furniture and name == "Furniture":
            continue
        raw_vertices = group.get("v") or []
        raw_faces = group.get("f") or []
        if not raw_vertices or not raw_faces:
            continue

        faces = []
        for face in raw_faces:
            try:
                indices = [int(index) for index in face]
            except (TypeError, ValueError):
                skipped_faces += 1
                continue
            if (len(indices) < 3
                    or any(index < 0 or index >= len(raw_vertices) for index in indices)
                    or len(set(indices)) != len(indices)):
                skipped_faces += 1
                continue
            faces.append(indices)
        if not faces:
            skipped_groups += 1
            continue

        vertices = []
        for vertex in raw_vertices:
            try:
                x, y, z = (float(value) for value in vertex[:3])
            except (TypeError, ValueError):
                vertices = []
                break
            vertices.append((x * ca - y * sa, x * sa + y * ca, z))
        if not vertices:
            skipped_groups += 1
            continue

        try:
            level = int(group.get("level", 0))
        except (TypeError, ValueError):
            level = 0

        mesh = bpy.data.meshes.new(f"FH_{name}")
        try:
            mesh.from_pydata(vertices, [], faces)
            mesh.update()
        except Exception:
            skipped_groups += 1
            bpy.data.meshes.remove(mesh)
            continue

        obj = bpy.data.objects.new(f"{name_prefix(level)}_{name}", mesh)
        obj["farmhouse_level"] = level
        obj["farmhouse_component"] = name
        obj["farmhouse_material"] = str(group.get("mat") or "")
        obj.parent = root
        obj.data.materials.append(_get_material(materials, style_key, str(group.get("mat") or "")))
        level_collection(level).objects.link(obj)
        used_levels.add(level)
        object_count += 1
        face_count += len(faces)

    try:
        trees = measured.get("trees") or []
    except TypeError:
        trees = []
    site_collection = level_collection(-1)
    tree_count = 0
    for tree in trees:
        try:
            tx, ty, size = (float(value) for value in tree[:3])
        except (TypeError, ValueError):
            continue
        if size <= 0:
            continue
        _add_tree(
            site_collection, root, style_key, materials,
            tx * ca - ty * sa, tx * sa + ty * ca, size, ca, sa, tree_count + 1,
        )
        tree_count += 1
    if tree_count:
        used_levels.add(-1)

    if object_count == 0 and tree_count == 0:
        bpy.data.objects.remove(root, do_unlink=True)
        for child in list(level_collections.values()):
            bpy.data.collections.remove(child)
        bpy.data.collections.remove(collection)
        raise ValueError("图纸中没有可以导入的几何。")

    for level, child in level_collections.items():
        if level not in used_levels and not child.objects:
            bpy.data.collections.remove(child)

    return {
        "collection": collection,
        "root": root,
        "style_key": style_key,
        "objects": object_count,
        "faces": face_count,
        "skipped_faces": skipped_faces,
        "skipped_groups": skipped_groups,
        "levels": floor_count,
        "trees": tree_count,
    }


# ---------------------------------------------------------------------------
# Properties
# ---------------------------------------------------------------------------

class FARMHOUSE_PG_settings(PropertyGroup):
    local_view: EnumProperty(
        name="当前场景机位", items=VIEW_ITEMS, default="southeast",
    )
    service_url: StringProperty(
        name="本地服务地址",
        default=DEFAULT_SERVICE_URL,
        description="Farmhouse 渲染服务地址，默认 http://127.0.0.1:8771",
    )
    pdf_path: StringProperty(
        name="平面图 PDF",
        subtype="FILE_PATH",
        description="工作台导出的方案图集 PDF",
    )
    preview_style: EnumProperty(
        name="导入风貌",
        items=STYLE_ITEMS,
        default="original",
        description="按原图或指定风貌导入 3D",
    )
    include_furniture: BoolProperty(
        name="导入家具",
        default=True,
        description="导入图纸中的家具组（Furniture）",
    )
    render_style: EnumProperty(
        name="渲染风貌",
        items=STYLE_ITEMS,
        default="original",
        description="效果图使用的建筑风貌；“原图风貌”会先分析图纸再渲染",
    )
    render_view: EnumProperty(
        name="渲染机位",
        items=VIEW_ITEMS,
        default="southeast",
    )
    render_quality: EnumProperty(
        name="渲染档位",
        items=QUALITY_ITEMS,
        default="draft",
    )
    remove_furniture: BoolProperty(
        name="效果图移除家具",
        default=False,
    )
    output_dir: StringProperty(
        name="效果图输出目录",
        subtype="DIR_PATH",
        default="",
        description="留空则保存到 PDF 所在目录",
    )
    service_status: StringProperty(default="")
    last_import_info: StringProperty(default="")
    render_status: StringProperty(default="")
    render_busy: BoolProperty(default=False)
    last_render: StringProperty(default="")


# ---------------------------------------------------------------------------
# Operators
# ---------------------------------------------------------------------------

def _validated_pdf(settings):
    raw = (settings.pdf_path or "").strip()
    if not raw:
        raise ServiceError("请先在插件面板选择平面图 PDF。")
    path = bpy.path.abspath(raw)
    if not os.path.isfile(path):
        raise ServiceError(f"找不到 PDF 文件：{path}")
    return path


class FARMHOUSE_OT_check_service(Operator):
    bl_idname = "farmhouse.check_service"
    bl_label = "检查服务"
    bl_description = "检查本地 Farmhouse 服务、版本与 Blender 状态"

    def execute(self, context):
        settings = context.scene.farmhouse_settings
        try:
            health = _check_health(settings)
        except ServiceError as error:
            settings.service_status = str(error)
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        blender = health.get("blender") or {}
        version = health.get("version") or "?"
        if blender.get("found"):
            message = f"服务正常 · v{version} · Blender 已就绪"
        else:
            message = f"服务正常 · v{version} · 未找到 Blender（无法渲染，但仍可导入 3D）"
        settings.service_status = message
        self.report({"INFO"}, message)
        return {"FINISHED"}


class FARMHOUSE_OT_import_plan(Operator):
    bl_idname = "farmhouse.import_plan"
    bl_label = "导入平面图到 Blender"
    bl_description = "解析 PDF 并把墙体、门窗、屋面和院落创建为可编辑的 Blender 对象"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.farmhouse_settings
        try:
            path = _validated_pdf(settings)
            data = _fetch_model(settings, path, settings.preview_style)
            result = import_plan_scene(
                context.scene, data, path,
                include_furniture=settings.include_furniture,
            )
        except ServiceError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        except Exception as error:
            traceback.print_exc()
            self.report({"ERROR"}, f"导入失败：{error}")
            return {"CANCELLED"}

        style_key = result["style_key"]
        info = (f"已导入 {result['objects']} 个构件组 / {result['faces']} 个面；"
                f"{result['levels']} 层；风貌 {style_key}")
        if result["skipped_faces"]:
            info += f"；跳过 {result['skipped_faces']} 个无效面"
        settings.last_import_info = info
        settings.service_status = "服务正常"

        root = result["root"]
        try:
            for obj in context.selected_objects:
                obj.select_set(False)
            root.select_set(True)
            context.view_layer.objects.active = root
        except Exception:
            pass
        self.report({"INFO"}, info)
        return {"FINISHED"}


# Match azimuth/elevation of the measured-model renderer. The camera distance
# is solved here from the edited geometry and the current output aspect ratio.
CAMERA_ANGLES = {
    "southeast": (34, 27),
    "aerial": (40, 38),
    "south": (0, 6),
    "west": (-90, 10),
    "southwest": (-40, 26),
}


def _plan_root(obj):
    while obj is not None:
        if obj.type == "EMPTY" and "farmhouse_pdf" in obj and "farmhouse_style" in obj:
            return obj
        obj = obj.parent
    return None


def _frame_points(context, root):
    scale = root.matrix_world.to_scale()
    if min(scale) < 1e-6 or max(scale) > min(scale) * 1.0001 or root.matrix_world.is_negative:
        raise ValueError("请先将根节点设为正向等比缩放，再创建相机")
    inverse = root.matrix_world.inverted()
    graph = context.evaluated_depsgraph_get()
    points = []
    for obj in root.children_recursive:
        if obj.type != "MESH" or obj.name not in context.scene.objects or obj.hide_render:
            continue
        evaluated = obj.evaluated_get(graph)
        if not len(evaluated.data.vertices):
            continue
        transform = inverse @ evaluated.matrix_world
        points.extend(transform @ Vector(v) for v in evaluated.bound_box)
    if not points or not all(math.isfinite(c) for p in points for c in p):
        raise ValueError("根节点下没有可用于取景的有效网格")
    center = Vector((min(axis) + max(axis)) * .5 for axis in zip(*points))
    return center, [p - center for p in points], scale.x


def _add_camera(scene, collection, root, key, label, center, points, scale):
    az, el = map(math.radians, CAMERA_ANGLES[key])
    direction = Vector((math.sin(az)*math.cos(el), -math.cos(az)*math.cos(el), math.sin(el)))
    orientation = (-direction).to_track_quat("-Z", "Y")
    data = bpy.data.cameras.new("农房 · " + label)
    data.lens = 45.0
    frame = data.view_frame(scene=scene)
    x_slope = max(abs(v.x / v.z) for v in frame)
    y_slope = max(abs(v.y / v.z) for v in frame)
    # Each corner must fit in both X and Y with a margin, including the corners
    # nearest the lens. This also handles portrait and non-square-pixel output.
    inverse = orientation.inverted()
    distance = max(z + 1.12 * max(abs(x)/x_slope, abs(y)/y_slope) + .15
                   for x, y, z in (inverse @ p for p in points))
    data.clip_start = min(.05, .05*scale)
    data.clip_end = max(100, 2 * scale * (distance + max(p.length for p in points)))
    obj = bpy.data.objects.new(data.name, data)
    obj["farmhouse_view"] = key
    collection.objects.link(obj)
    obj.parent = root
    obj.location = center + direction*distance
    obj.rotation_euler = orientation.to_euler()


class FARMHOUSE_OT_plan_cameras(Operator):
    bl_idname = "farmhouse.plan_cameras"
    bl_label = "补齐五个机位"
    bl_description = "选中已导入的农房或构件，按当前画幅创建缺少的相机，保留手调机位"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _plan_root(context.active_object) is not None

    def execute(self, context):
        root = _plan_root(context.active_object)
        scene = context.scene
        existing = {c.get("farmhouse_view") for c in root.children
                    if c.type == "CAMERA" and c.name in scene.objects}
        missing = [(k, label) for k, label, _ in VIEW_ITEMS if k not in existing]
        if missing:
            try:
                framing = _frame_points(context, root)
            except ValueError as exc:
                self.report({"WARNING"}, str(exc))
                return {"CANCELLED"}
            collection = next(c for c in root.users_collection if c in [scene.collection, *scene.collection.children_recursive])
            for key, label in missing:
                _add_camera(scene, collection, root, key, label, *framing)
        self.report({"INFO"}, f"新增 {len(missing)} 个机位，已有机位保持原样")
        return {"FINISHED"}


class FARMHOUSE_OT_activate_view(Operator):
    bl_idname = "farmhouse.activate_view"
    bl_label = "切换活动相机"
    bl_description = "将选定机位设为当前场景的活动相机，并在 3D 视图中取景"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _plan_root(context.active_object) is not None

    def execute(self, context):
        root = _plan_root(context.active_object)
        key = context.scene.farmhouse_settings.local_view
        camera = next((c for c in root.children if c.type == "CAMERA"
                       and c.name in context.scene.objects and c.get("farmhouse_view") == key), None)
        if camera is None:
            self.report({"WARNING"}, "当前房屋缺少该机位，请先补齐五个机位")
            return {"CANCELLED"}
        context.scene.camera = camera
        if context.area and context.area.type == "VIEW_3D":
            context.space_data.camera = camera
            context.space_data.region_3d.view_perspective = "CAMERA"
        return {"FINISHED"}


_RENDER_JOBS = {}
_SCENE_JOBS = {}


def _scene_settings(scene_name):
    scene = bpy.data.scenes.get(scene_name)
    if scene is None or not hasattr(scene, "farmhouse_settings"):
        return None, None
    return scene, scene.farmhouse_settings


def _finish_job(job_id, message):
    job = _RENDER_JOBS.pop(job_id, None)
    if not job:
        return
    _SCENE_JOBS.pop(job["scene"], None)
    scene, settings = _scene_settings(job["scene"])
    if settings is not None:
        settings.render_busy = False
        settings.render_status = message
    print("[Farmhouse] " + message)


def _show_image_in_editors(image):
    try:
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == "IMAGE_EDITOR":
                    area.spaces.active.image = image
    except Exception:
        pass


def _save_render(job, png_bytes):
    out_dir = job.get("output_dir") or os.path.dirname(job["pdf_path"]) or tempfile.gettempdir()
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError:
        out_dir = tempfile.gettempdir()
    stem = Path(job["pdf_path"]).stem or "plan"
    stamp = time.strftime("%Y%m%d_%H%M%S")
    filename = f"{stem}_render_{job['style_key']}_{job['view']}_{stamp}.png"
    filepath = os.path.join(out_dir, filename)
    with open(filepath, "wb") as stream:
        stream.write(png_bytes)
    return filepath


def _poll_render_jobs():
    if not _RENDER_JOBS:
        return None
    for job_id, job in list(_RENDER_JOBS.items()):
        scene, settings = _scene_settings(job["scene"])
        if settings is None:
            _RENDER_JOBS.pop(job_id, None)
            _SCENE_JOBS.pop(job["scene"], None)
            continue
        try:
            state = _fetch_render_status(settings, job_id)
        except ServiceError as error:
            job["poll_failures"] = job.get("poll_failures", 0) + 1
            if job["poll_failures"] >= 3:
                _finish_job(job_id, f"渲染失败：{error}")
            else:
                elapsed = int(time.time() - job["started"])
                settings.render_status = f"等待渲染服务… {elapsed}s（{job['poll_failures']}/3）"
            continue

        job["poll_failures"] = 0
        status = state.get("status")
        elapsed = int(time.time() - job["started"])
        if status in ("queued", "running"):
            settings.render_status = f"Blender Cycles 渲染中… {elapsed}s"
            continue
        if status == "failed":
            _finish_job(job_id, "渲染失败：" + str(state.get("error") or "未知错误"))
            continue
        if status == "done":
            try:
                png = _download_png(settings, state.get("url"))
                filepath = _save_render(job, png)
                image = bpy.data.images.load(filepath, check_existing=True)
                _show_image_in_editors(image)
                settings.last_render = filepath
                _finish_job(job_id, f"渲染完成，用时 {int(time.time() - job['started'])} 秒：{filepath}")
            except Exception as error:
                _finish_job(job_id, f"渲染结果保存失败：{error}")
            continue
    return 1.0 if _RENDER_JOBS else None


def _ensure_timer():
    try:
        if not bpy.app.timers.is_registered(_poll_render_jobs):
            bpy.app.timers.register(_poll_render_jobs, first_interval=1.0)
    except Exception:
        traceback.print_exc()


class FARMHOUSE_OT_render_effect(Operator):
    bl_idname = "farmhouse.render_effect"
    bl_label = "渲染效果图"
    bl_description = "调用本机 Blender 渲染服务生成当前 PDF 的效果图（不会修改当前场景）"
    bl_options = {"REGISTER"}

    def execute(self, context):
        settings = context.scene.farmhouse_settings
        if _SCENE_JOBS.get(context.scene.name):
            self.report({"WARNING"}, "当前场景已有一个渲染任务在进行中。")
            return {"CANCELLED"}
        try:
            path = _validated_pdf(settings)
            style = settings.render_style
            if style == "original":
                summary = _analyze_pdf(settings, path)
                style = str((summary.get("summary") or {}).get("original_style") or "xinjie")
            payload = _submit_render(
                settings, path, style, settings.render_view, settings.render_quality,
                settings.remove_furniture,
            )
            job_id = payload.get("job_id")
            if not job_id:
                raise ServiceError(payload.get("error") or "服务没有返回渲染任务编号。")
        except ServiceError as error:
            settings.render_status = str(error)
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}

        settings.render_busy = True
        settings.render_status = "Blender Cycles 渲染中… 0s"
        output_dir = bpy.path.abspath(settings.output_dir) if settings.output_dir else ""
        _RENDER_JOBS[job_id] = {
            "scene": context.scene.name,
            "started": time.time(),
            "pdf_path": path,
            "style_key": style,
            "view": settings.render_view,
            "quality": settings.render_quality,
            "output_dir": output_dir,
            "poll_failures": 0,
        }
        _SCENE_JOBS[context.scene.name] = job_id
        _ensure_timer()
        self.report({"INFO"}, "渲染任务已提交，完成后会在插件面板显示保存路径。")
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Panel + registration
# ---------------------------------------------------------------------------

class FARMHOUSE_PT_main(Panel):
    bl_label = "农房平面图工具"
    bl_idname = "FARMHOUSE_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "农房"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.farmhouse_settings

        box = layout.box()
        box.label(text="本地服务（请先运行）", icon="NETWORK")
        box.prop(settings, "service_url", text="")
        row = box.row(align=True)
        row.operator("farmhouse.check_service", icon="VIEWZOOM")
        row.operator("wm.url_open", text="项目页", icon="URL").url = DOCS_URL
        if settings.service_status:
            box.label(text=settings.service_status, icon="INFO")

        box = layout.box()
        box.label(text="1. 导入平面图 3D", icon="IMPORT")
        box.prop(settings, "pdf_path", text="")
        box.prop(settings, "preview_style", text="风貌")
        box.prop(settings, "include_furniture")
        box.operator("farmhouse.import_plan", icon="IMPORT")
        if settings.last_import_info:
            box.label(text=settings.last_import_info, icon="CHECKMARK")

        box = layout.box()
        box.label(text="2. 当前场景 · 可编辑机位", icon="CAMERA_DATA")
        box.label(text="先选中导入的房屋或构件")
        box.operator("farmhouse.plan_cameras")
        box.prop(settings, "local_view", text="")
        box.operator("farmhouse.activate_view")
        box.label(text="按 F12 使用当前场景的材质与灯光")

        box = layout.box()
        box.label(text="3. 原始 PDF · 服务渲染", icon="RENDER_STILL")
        box.prop(settings, "render_style", text="风貌")
        box.prop(settings, "render_view", text="机位")
        box.prop(settings, "render_quality", text="档位")
        box.prop(settings, "remove_furniture")
        box.prop(settings, "output_dir", text="输出目录")
        row = box.row()
        row.enabled = not settings.render_busy
        row.operator(
            "farmhouse.render_effect",
            icon="RENDER_STILL",
            text="渲染中…" if settings.render_busy else "渲染效果图",
        )
        if settings.render_status:
            box.label(text=settings.render_status, icon="INFO")
        if settings.last_render:
            box.label(text="上次结果：" + os.path.basename(settings.last_render))


CLASSES = (
    FARMHOUSE_PG_settings,
    FARMHOUSE_OT_check_service,
    FARMHOUSE_OT_import_plan,
    FARMHOUSE_OT_plan_cameras,
    FARMHOUSE_OT_activate_view,
    FARMHOUSE_OT_render_effect,
    FARMHOUSE_PT_main,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.farmhouse_settings = PointerProperty(type=FARMHOUSE_PG_settings)


def unregister():
    try:
        if bpy.app.timers.is_registered(_poll_render_jobs):
            bpy.app.timers.unregister(_poll_render_jobs)
    except Exception:
        pass
    _RENDER_JOBS.clear()
    _SCENE_JOBS.clear()
    try:
        del bpy.types.Scene.farmhouse_settings
    except Exception:
        pass
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
