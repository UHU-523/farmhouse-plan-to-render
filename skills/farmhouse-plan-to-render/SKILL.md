---
name: farmhouse-plan-to-render
description: 使用本地 Blender 为农房方案图集渲染指定视角或成套 PNG，并可导出 GLB。
---

# 农房多机位渲染

使用已安装的 farmhouse-plan-to-render 项目和对应的 Python 环境，传入绝对路径。Skill 单独复制到其他位置后，在脚本参数中添加 `--project` 指向可信项目根目录。脚本放在仓库原位时可自动定位。输入只取用户指定图纸，服务保持本地运行。扫描图片和普通打印 PDF 可能无法读取。遇到院门被墙遮挡时，检查服务是否已更新至 v1.2.2 或以上，并核对图集有无通至红线的路径。无法确认时请标明待核。用户要求试用时可采用项目的 samples/sample-plan.pdf，说明这是合成样例。

将用户要求映射到本地 Blender Cycles 的机位与风貌，默认沿用原图风貌。先用可信项目根目录的 `python render_plan.py --check` 核对 Blender 和可用风貌。用当前 Skill 目录下的脚本生成用户指定机位。

```text
python -B -X utf8 scripts/run.py "方案.pdf" --views south aerial --quality draft --glb --out "庭院两景"
```

东南主视角 southeast，鸟瞰 aerial，正南 south，西侧 west，西南 southwest。整套五张用 --views all。快速、标准、高清分别为 draft、standard、high。需要模型时加 --glb，首张附带 GLB。用户明确要风貌时用 --style 和检查结果中的键。使用新输出目录，失败保留已完成文件并报告机位。核实图像、视角和文件数，注明主要遮挡或简化几何。调整 Blender 场景后应在原生相机下出图，脚本按 PDF 重新构建。
