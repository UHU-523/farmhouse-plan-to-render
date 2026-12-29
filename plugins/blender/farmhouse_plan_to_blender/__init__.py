# SPDX-License-Identifier: MIT
bl_info = {
    "name": "Farmhouse Plan Tools",
    "author": "UHU-523",
    "version": (1, 1, 0),
    "blender": (4, 4, 0),
    "location": "View3D > Sidebar (N) > 农房",
    "description": "从农房方案图集 PDF 导入可编辑模型，生成五个本地机位或用服务渲染原图",
    "category": "3D View",
    "doc_url": "https://uhu-523.github.io/farmhouse-plan-to-render/",
    "tracker_url": "https://github.com/UHU-523/farmhouse-plan-to-render/issues",
}

if "bpy" in locals():
    import importlib

    from . import farmhouse_ops

    importlib.reload(farmhouse_ops)
else:
    from . import farmhouse_ops


def register():
    farmhouse_ops.register()


def unregister():
    farmhouse_ops.unregister()
