# SPDX-License-Identifier: MIT
bl_info = {
    "name": "Farmhouse Plan Tools",
    "author": "UHU-523",
    "version": (1, 0, 0),
    "blender": (4, 4, 0),
    "location": "View3D > Sidebar (N) > 农房",
    "description": "从农房方案图集 PDF 导入 3D 场景，并调用本地 Farmhouse 渲染服务生成效果图",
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
