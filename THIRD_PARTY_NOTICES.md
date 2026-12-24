# 第三方组件与数据声明

本项目代码以 [MIT License](LICENSE) 发布。下列组件、数据或资源保留其各自许可；本仓库不重新授权这些第三方内容。

## 随仓库分发的代码与资源

| 组件 | 版本 | 许可 | 位置 / 说明 |
| --- | --- | --- | --- |
| conceptdesign | 1.0.1 | MIT，Copyright (c) 2026 Mehran Gharooni | `vendor/conceptdesign/`；许可证见 `vendor/conceptdesign/LICENSE.txt` |
| py_straight_skeleton | 0.1.0 | BSD-3-Clause，Copyright (c) 2024 ICON | `vendor/py_straight_skeleton/`；许可证见 `vendor/py_straight_skeleton-0.1.0.dist-info/LICENSE` |
| Poly Haven 材质贴图 | — | CC0 1.0 | Bricks059、Plaster007、Tiles074，位于 `assets/textures/`；来源 https://polyhaven.com/ |
| 行政区划快照 `china-2025.json` | 2025 年度 | 主来源 CC BY 4.0，补充来源 CC0 1.0 | `src/assets/administrative/`；来源、固定提交与输入 SHA-256 见该目录 README 与许可证文件 |

## 外部应用

| 组件 | 许可 | 说明 |
| --- | --- | --- |
| Blender | GPL 系列许可（具体版本见 Blender 官方文档） | 本仓库**不捆绑** Blender。需要用户另行安装 Blender 4.4+ / 5.x，并由本工具以命令行方式调用。Blender 自身的许可义务与再分发规则由 Blender 官方决定。 |

## 通过 pip 安装的 Python 依赖（不随仓库捆绑）

| 依赖 | 许可 | 项目主页 |
| --- | --- | --- |
| Flask | BSD-3-Clause | https://github.com/pallets/flask |
| PyMuPDF（pymupdf） | AGPL-3.0 或商业许可 | https://github.com/pymupdf/PyMuPDF |
| Shapely | BSD-3-Clause | https://github.com/shapely/shapely |
| pypdf | BSD-3-Clause | https://github.com/py-pdf/pypdf |
| ezdxf | MIT | https://github.com/mozman/ezdxf |

> PyMuPDF 采用 AGPL-3.0（另有商业授权）。如果本项目用于分发或网络服务，请自行确认 PyMuPDF 许可义务，或替换为已获授权的版本。Blender 以 GPL 许可发布，本仓库只通过命令行调用，不链接其代码；分发时仍须遵守 Blender 自身的许可要求。

## 项目数据

- `data/` 下的规则、来源索引与区域参考数据来自项目既有资料，随本工具提供解析上下文。原始法规、规范的效力以官方发布为准。
- `samples/sample-plan.pdf` 为工作台生成的**合成测试**图集，用于演示与测试；不包含真实地块、住户或个人数据。
- 行政区划补充数据与许可信息以其目录内 LICENSE 文件为准。

## 许可证文本

- MIT：见仓库根目录 `LICENSE`、`vendor/conceptdesign/LICENSE.txt`。
- BSD-3-Clause：见 `vendor/py_straight_skeleton-0.1.0.dist-info/LICENSE`。
- CC BY 4.0 / CC0 1.0：见 `src/assets/administrative/` 中的许可证文件。
- Blender：见 https://www.blender.org/about/license/ 。
