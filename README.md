# 农房平面图转效果图

**同一栋房子，站在院门前看立面，换到空中看屋顶。** 用一份方案图集连续渲染五个角度，下载单张 PNG、机位对照图，或把模型带进 Blender 继续设计。

[下载完整工具](https://github.com/UHU-523/farmhouse-plan-to-render/releases/download/v1.2.2/farmhouse-plan-to-render-v1.2.2.zip) · [Blender 插件](https://github.com/UHU-523/farmhouse-plan-to-render/releases/download/v1.2.2/farmhouse-plan-to-blender-1.1.0.zip) · [查看示例图集](samples/sample-plan.pdf)

> 请先准备本机 Blender 和带内嵌模型的农房方案图集。部分旧版图纸只能推断简化几何，扫描件和普通 CAD 打印 PDF 无法保证识别。插件依赖本机服务。第一次试用可直接载入仓库示例。

[![License: MIT](https://img.shields.io/badge/license-MIT-17584a.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-2b7c66.svg)](requirements.txt)
[![Blender](https://img.shields.io/badge/Blender-4.4%2B%20%2F%205.x-2b7c66.svg)](https://www.blender.org/download/)

独立工具源自农房设计工作台 V19，v1.2.2 改进了斜边院门和分户步道建模。图纸解析和场景计算在本机完成。

从院外到院内，换个机位也能看清斜边院门的开口。 [下载独立 Skill](https://github.com/UHU-523/farmhouse-plan-to-render/releases/download/v1.2.2/farmhouse-plan-to-render-skill-v1.2.2.zip) · [查看使用说明](docs/USAGE.md)

> 需要可交互的 3D 查看与房间量测？见配套仓库：[farmhouse-plan-to-3d](https://github.com/UHU-523/farmhouse-plan-to-3d)。
>
> 在线介绍与下载页：[uhu-523.github.io/farmhouse-plan-to-render](https://uhu-523.github.io/farmhouse-plan-to-render/)。





![同一份合成图集的五个机位，快速档实渲染](docs/screenshots/views-v12.png)

## 五机位成套出图与 Blender 相机组

### 同一方案，五个视角

1. 网页载入示例，选择风貌与第一个机位。打开「五机位成套出图」，建议先用快速档确认构图。五张依次渲染，请保持页面打开。勾选 GLB 后仅首张同时导出模型。
2. 想提前结束可点「完成这张后停止」。已完成的图片留在本次生成记录，至少两张时可下载本组对照图。新一组开始前请先保存对照图。途中失败可下载已完成单图，重试会从头开始。
3. 需要手调镜头时，在 Blender 插件导入模型，选中房屋或其构件，点「补齐五个机位」。切换活动相机，检查围墙和树木遮挡，调整材质与灯光后按 F12。重复补齐会保留已调好的相机。插件调用本机服务出图时仍读取原始 PDF。

带风貌参数且有足够空间时，模型会按风格组合窗间构件、挑檐、横梁与格心。机位名称以模型局部方向为准。

### 用自然语言调用

> 用这份方案图集出正南和鸟瞰两张快速效果图，保留 GLB。

完整工具内含 [Codex Skill](skills/farmhouse-plan-to-render/SKILL.md)。先安装本仓库的 Python 依赖。把 `skills/farmhouse-plan-to-render` 整个目录复制到 `~/.codex/skills/`，重启会话后输入 `$farmhouse-plan-to-render` 和图集路径。单独下载 Skill 也要保留完整工具，告诉助手项目根目录与 Python 环境。脚本在仓库中可直接运行，复制到外部时添加 `--project "项目根目录"`。

```bash
python -X utf8 skills/farmhouse-plan-to-render/scripts/run.py samples/sample-plan.pdf --views south aerial --quality draft --glb --out two-views
```

使用新输出路径。脚本会在文件已存在或解析失败时停止。

## 功能

- **平面图 PDF → 渲染任务**：上传方案图集 PDF，自动解析并送入本机 Blender。
- **8 种建筑风貌**：新中式、江南、浙东、现代、闽南、徽派、苏式园林、欧式；带风貌参数的图集可按新风貌重算几何。
- **5 个预设机位**：东南主视角、鸟瞰、正南立面、西侧人视、西南鸟瞰；相机距离按院落与建筑高度计算。
- **3 档质量**：快速 960×600 / 32 采样、标准 1440×900 / 96 采样、高清 1920×1200 / 192 采样。
- **PNG + GLB**：默认同时导出渲染图和可继续编辑的 GLB 模型（可关闭）。
- **保留/移除图纸家具**：按图纸内 `Furniture` 组控制。
- **网页、API、CLI 三用**：页面点即用，也可以脚本化批量渲染。
- **完全本机**：Blender 本地渲染，不上传云端、不需要 AI API Key。
- **异步队列**：单 Blender 工作线程，任务排队；返回进度、耗时和下载地址。
- **本地配置**：端口、上传上限、Blender 路径、超时、默认档位、结果保留数量均可配置。

## 快速开始

### 环境要求

| 项 | 要求 |
| --- | --- |
| 操作系统 | Windows 10/11（主要支持），macOS/Linux 可用 Python + CLI 方式运行 |
| Python | 64 位 3.10+，推荐 3.12（已在 3.12.7 测试） |
| Blender | **4.4+ 或 5.x**，已在 Blender 5.1.2 测试；未捆绑在仓库中 |
| 浏览器 | 支持 ES Modules；建议 Edge / Chrome / Firefox（平面图预览使用浏览器内置 PDF 查看器） |

### 1. 安装 Blender

从 https://www.blender.org/download/ 安装 Blender 4.4 或 5.x。默认安装路径（`C:\Program Files\Blender Foundation\Blender <版本>\blender.exe`）会被自动发现。若安装在别处，请在 `config.json` 中指定 `blender_exe`（详见下文）。

### 2. 启动

Windows 双击 `start.cmd`。首次运行会在仓库内创建 `.venv` 并安装 Python 依赖，然后启动浏览器。

手动方式：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py --open
```

macOS / Linux：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py --open
```

默认地址 `http://127.0.0.1:8771/`；端口被占用时会自动尝试后 10 个端口。

### 3. 检查 Blender

```powershell
.\.venv\Scripts\python.exe app.py --check
```

应显示 `OK    Blender` 和实际路径。也可以在终端执行 `blender --version` 验证。

### 4. 用示例生成第一张图

1. 点击**「载入示例」**。
2. 等识别结果出现（示例为 2 层、21 个房间、苏式园林原始风貌）。
3. 默认档位是**快速**（960×600，32 采样）；想直接出最终图可切到标准档。
4. 点击**「生成效果图」**（右上角按钮始终可见）。
5. 完成后下载 PNG；GLB 导出默认开启。
6. 需要重试或换参数，直接再点生成；本次页面会话的生成记录会显示在下方。

也可以打开 `http://127.0.0.1:8771/?sample=1` 自动载入示例；加 `&render=1` 会在分析完成后自动按当前设置提交渲染。

## 使用与输出

- **上传 PDF**：优先使用工作台导出的方案图集 PDF；旧版/外部 PDF 会进入简化几何模式。
- **图纸识别**：显示层数、房间数、院落/建筑尺寸、原始风貌、模式（实测模型/简化几何）以及图纸带来的警告（如车位、开口待核）。
- **建筑风貌**：切换时如果图集支持 `can_preview`，服务端会按新风貌重新解析几何；不支持时沿用原图几何并应用材质风格。
- **机位**：5 个固定预设；方位以图纸 +Y 为基准。
- **保留图纸家具**：默认开启；取消后渲染会移除 `Furniture` 组。
- **同时导出 GLB**：默认开启；关闭后只保留 PNG。
- **效果图下载**：结果浮层提供「下载 PNG」与「下载 GLB」，元数据徽标显示风格、视角、档位、分辨率、采样数和耗时。
- **平面图预览**：原生浏览器 PDF 查看器，用于对照原图。
- **生成记录**：本次页面会话中最多 12 个缩略图，点击切换结果；不持久化到数据库。

更详细的界面说明、耗时数据和故障排查见 **[docs/USAGE.md](docs/USAGE.md)**。

### 输出质量与耗时

| 档位 | 分辨率 | Cycles 采样 | 本机 CPU 实测（示例图） | 用途 |
| --- | --- | --- | --- | --- |
| 快速 `draft` | 960×600 | 32 | 约 10–14 秒 | 默认档，检查构图和风格 |
| 标准 `standard` | 1440×900 | 96 | 约 6 分钟 | 推荐出图，接近原始工作台质量 |
| 高清 `high` | 1920×1200 | 192 | 明显更久 | 更多细节 |

实际耗时取决于 GPU/CPU、场景复杂度和 GLB 导出。Blender 脚本会优先尝试 GPU，不可用时回退 CPU。默认超时 900 秒；可在配置中调整。

### 输入 PDF 兼容性

- **推荐**：农房设计工作台导出的方案图集 PDF（内嵌模型、页绑定和房间清单）。可得到精确的实测几何与完整场景。
- **兼容**：旧版/外部纯图形 PDF 会按图形推断简化几何，细节较少；结果徽标会显示「简化几何」。
- 默认上传上限 16 MiB（`max_upload_mb`），仅支持 PDF，不支持加密或扫描图片式图纸。
- 本工具用于方案展示与设计沟通，不替代施工图、专业审图和现场复核。

## Blender 插件

在 Blender 4.4+ / 5.x 内直接使用 Farmhouse：从 PDF 生成可编辑的 3D 场景，并调用本机服务渲染效果图。

- 下载安装包：[farmhouse-plan-to-blender-1.1.0.zip](https://github.com/UHU-523/farmhouse-plan-to-render/releases/download/v1.2.2/farmhouse-plan-to-blender-1.1.0.zip)
- 在线介绍与下载页：[uhu-523.github.io/farmhouse-plan-to-render](https://uhu-523.github.io/farmhouse-plan-to-render/)
- 插件详细说明：[plugins/blender/farmhouse_plan_to_blender/README.md](plugins/blender/farmhouse_plan_to_blender/README.md)

### 安装

1. 先按下文启动本机服务（`start.cmd` 或 `python app.py`）。
2. 下载上面的 `.zip`，**不要解压**。
3. Blender：`编辑 > 偏好设置 > 插件` → 右上角下拉菜单 / `Get Extensions` 的 `Install from Disk…` → 选择该 zip。
4. 启用 **Farmhouse Plan Tools**；在 3D 视图按 `N`，切换到侧栏 **农房** 页签。
5. 填写 PDF 路径，点击「导入平面图到 Blender」或「渲染效果图」。

### 功能

- **导入 3D**：调用 `/api/model`，在同一份 PDF 基础上生成分层集合（场地 / 各层 / 屋顶）与独立构件组，并赋予基础材质；按 `trees` 数据补充简化树木。
- **渲染效果图**：调用本机 `/api/render`，完成后把 PNG 保存到 PDF 目录或指定输出目录，并在面板显示完整路径。
- **注意**：渲染以原始 PDF 为准，不会渲染你在 Blender 中手动修改的场景；如需使用修改后的场景，请直接在 Blender 内渲染。
- **环境**：Blender 4.4+ / 5.x（已在 5.1.2 安装测试）；插件只使用 Blender 内置 Python 标准库。

SketchUp 插件在配套仓库：[farmhouse-plan-to-3d · SketchUp 扩展](https://github.com/UHU-523/farmhouse-plan-to-3d/tree/main/plugins/sketchup)。

## 配置

配置模板：[config.example.json](config.example.json)。复制为 `config.json` 后按需修改（已加入 `.gitignore`）：

```json
{
  "host": "127.0.0.1",
  "port": 8771,
  "open_browser": true,
  "allow_remote": false,
  "max_upload_mb": 16,
  "blender_exe": "",
  "render_timeout_s": 900,
  "default_quality": "draft",
  "max_keep_renders": 100
}
```

| 配置项 | 默认 | 说明 |
| --- | --- | --- |
| `host` | `127.0.0.1` | 监听地址；局域网共享设 `0.0.0.0` |
| `port` | `8771` | 端口；0 为自动分配 |
| `open_browser` | `true` | 启动后打开浏览器 |
| `allow_remote` | `false` | 允许非本机访问；仅可信网络启用 |
| `max_upload_mb` | `16` | PDF 上传上限 |
| `blender_exe` | `""` | Blender 可执行文件；空则自动查找 |
| `render_timeout_s` | `900` | 单次渲染超时（秒） |
| `default_quality` | `draft` | 默认档位：`draft` / `standard` / `high` |
| `max_keep_renders` | `100` | 保留的最新渲染任务数 |

环境变量：`PLANRENDER_HOST`、`PLANRENDER_PORT`、`PLANRENDER_OPEN_BROWSER`、`PLANRENDER_ALLOW_REMOTE`、`PLANRENDER_MAX_UPLOAD_MB`、`PLANRENDER_BLENDER_EXE`、`PLANRENDER_RENDER_TIMEOUT_S`、`PLANRENDER_DEFAULT_QUALITY`、`PLANRENDER_MAX_KEEP_RENDERS`、`PLANRENDER_CONFIG`。同时兼容 `BLENDER_EXE`。

Blender 自动查找顺序：`BLENDER_EXE` / `PLANRENDER_BLENDER_EXE` → `C:\Program Files\Blender Foundation\Blender *\blender.exe`（取最高版本）→ `PATH` → 默认 4.4 路径。完整规则见 **[docs/CONFIGURATION.md](docs/CONFIGURATION.md)**。

### 局域网访问

把 `host` 改为 `0.0.0.0` 会自动放开 Host 校验；建议同时显式设置 `"allow_remote": true`。服务没有登录鉴权，开启共享前请确认网络可信，**不要暴露公网**。

## 命令行渲染

`render_plan.py` 与网页共用解析、场景构建和 Blender 队列：

```powershell
# 原始风貌 + 快速档，移除家具，仅输出 PNG
.\.venv\Scripts\python.exe render_plan.py samples\sample-plan.pdf `
  --view aerial --quality draft --remove-furniture --no-glb `
  --out output\aerial.png

# 指定新中式 + 标准档 + GLB
.\.venv\Scripts\python.exe render_plan.py path\to\plan.pdf `
  --style xinzhongshi --view southeast --quality standard `
  --out renders\front.png

# 仅检查 Blender 与可用选项
.\.venv\Scripts\python.exe render_plan.py --check
```

常用方式：

```text
--style            省略时使用图纸原始风貌
--view             southeast | aerial | south | west | southwest
--quality          draft | standard | high
--remove-furniture 移除家具组
--no-glb           不导出 GLB
--out              输出 PNG 路径；GLB 放到同名 .glb
--timeout          单次 Blender 超时
--blender          指定本次 Blender 路径
```

## API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 服务、Blender、风格/机位/档位清单 |
| GET | `/api/sample` | 下载示例 PDF |
| POST | `/api/analyze` | 解析 PDF 返回摘要 |
| POST | `/api/model` | 返回完整解析结果与实测几何（供 Blender 插件等使用） |
| POST | `/api/render` | 上传 PDF 与参数，排队渲染 |
| GET | `/api/render/status/<id>` | 轮询状态并取回 `url` / `glb_url` |
| GET | `/renders/<id>.png`、`.glb` | 读取渲染结果 |

示例：

```powershell
$job = curl.exe -s -F "file=@samples\sample-plan.pdf" -F "style=suzhou" `
  -F "view=southeast" -F "quality=draft" -F "export_glb=1" `
  http://127.0.0.1:8771/api/render | ConvertFrom-Json
curl.exe -s "http://127.0.0.1:8771/api/render/status/$($job.job_id)"
```

请求字段、状态值和错误码详见 **[docs/API.md](docs/API.md)**。

## 项目结构

```text
farmhouse-plan-to-render/
├─ app.py                     Flask 服务与 Web/API 路由
├─ render_service.py          解析 → 场景 → 任务的服务层
├─ render_plan.py             命令行渲染入口
├─ config.py                  配置加载与校验
├─ config.example.json        配置模板
├─ requirements.txt           依赖（支持版本范围）
├─ requirements-lock.txt      实际测试版本
├─ start.cmd / start.sh       一键启动脚本
├─ src/                       解析核心与 Blender 渲染脚本
│  ├─ pdf_site_parser.py      图集 PDF 解析器
│  ├─ sheet_binding.py        页绑定哈希校验
│  ├─ scheme_scene.py         实测几何网格
│  ├─ blender_render.py       Blender 无头渲染管线（含队列、脚本生成）
│  └─ assets/administrative/  行政区划快照及许可
├─ vendor/                    conceptdesign、py_straight_skeleton 及许可
├─ data/                      解析时读取的规则与区域参考
├─ assets/textures/           Blender 材质贴图
├─ plugins/blender/            Blender 插件源码、安装说明与构建脚本
├─ web/                       网页工作台（HTML/CSS/JS，无框架）
├─ docs/                      使用、配置、API 文档
├─ samples/                   示例 PDF
├─ tests/                     服务与 API 测试（含按需 Blender 集成测试）
└─ output/renders/            生成结果（运行时目录，已忽略）
```

### 渲染链路

```text
方案图集 PDF
   │  POST /api/analyze（摘要） / POST /api/render
   ▼
pdf_site_parser.py → measured 几何；可选 preview_style 重算风貌
   │
   ▼
render_service.py（风格、机位、档位、家具过滤、GLB 开关）
   │  单工作线程队列
   ▼
blender_render.py（生成 Blender Python 脚本）
   │  blender -b --python ...
   ▼
Cycles 渲染 → output/renders/<id>.png
   └────────→ glTF 导出 → <id>.glb（可选）
```

- Python 解析依赖 PyMuPDF、Shapely、pypdf、ezdxf 以及仓库内的 `conceptdesign`、`py_straight_skeleton`。
- Blender 只通过命令行调用，不修改系统 Blender 安装，也不向全局环境写入插件。
- 渲染队列是单线程，避免多个 Blender 进程同时占满 CPU。

## 开发与测试

```powershell
# 代码、解析、场景与 API 的单元测试（不需要 Blender）
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# 连同一次真实 Blender 快速档渲染（在本机约十几秒）
$env:RUN_BLENDER_TESTS = '1'
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试覆盖：

- 样例解析、摘要、实测模型判断、风格预览重算几何、家具过滤；
- 测量场景的机位/档位/分辨率与 GLB 开关；
- 无效参数、无效 PDF；
- `/api/health`、`/api/sample`、`/api/analyze`、`/api/model`、未知任务与非法文件名；
- 可选的 Blender 集成测试：快速档渲染、PNG 读取、GLB 关闭时为空。

当前基线：Windows 11 / Python 3.12.7 / Blender 5.1.2，**14 项测试全部通过**（其中 1 项 Blender 测试需 `RUN_BLENDER_TESTS=1`）。

## 隐私与安全

- 上传 PDF 只在单次请求中解析；结果文件写入本机 `output/renders/`。
- 默认只接受本机回环 Host 与同源请求，设置 CSP、`nosniff`、禁止被其他页面嵌入等响应头。
- 无云端 AI、无 API Key、无浏览器端遥测。
- 无登录鉴权；开启局域网访问前请评估风险，不要暴露到公网。
- Blender 会以当前用户权限运行本地脚本；请使用可信的 Blender 安装与输入文件。

## 已知限制

- 图像的真实感取决于 Blender 版本、本机显卡/CPU、输入 PDF 的几何完整度和风格参数。
- 旧版/外部 PDF 走简化几何模式，渲染结果不保证与图纸完全一致。
- 标准档在 CPU 上可能需要数分钟；可先用默认快速档检查，或降低采样、使用 GPU 加速。
- 结果不是施工图或报建成果；尺寸、构造与合规性请以审批图纸为准。
- 平面图预览依赖浏览器内置 PDF 查看器；某些精简浏览器可能无法显示。

## 常见问题

**顶部显示未检测到 Blender？**  
安装 Blender 4.4+ / 5.x，运行 `app.py --check`，或把 `blender_exe` 设置为绝对路径后重启服务。`BLENDER_EXE` 环境变量同样可用。

**标准档太慢怎么办？**  
使用默认的快速档先确认构图，再对最终方案使用标准/高清；或调大 `render_timeout_s` 并关闭 GLB 导出以略少 IO。

**结果里没有 GLB？**  
检查「同时导出 GLB 模型」是否勾选；如果 Blender 的 glTF 导出失败，PNG 仍可能成功，此时 `glb_url` 为空。

**能用 AI 生图 API 吗？**  
本仓库专注本机 Blender Cycles 渲染，不接入云端生图 API，也不需要 API Key。

**和 3D 仓库如何配合？**  
先用 [farmhouse-plan-to-3d](https://github.com/UHU-523/farmhouse-plan-to-3d) 核对几何与房间，再用这里的 CLI/API 出最终效果图。

## 第三方组件与许可

本项目代码以 MIT 许可发布，详见 [LICENSE](LICENSE)。主要第三方组件：

- **Blender** — GPL 系列许可；本仓库不包含 Blender，需单独安装
- **conceptdesign** — MIT
- **py_straight_skeleton** — BSD-3-Clause
- **Poly Haven 材质贴图**（Bricks059、Plaster007、Tiles074）— CC0
- **行政区划数据** — CC BY 4.0 / CC0，来源与许可文件位于 `src/assets/administrative/`
- Python 依赖 Flask、PyMuPDF、Shapely、pypdf、ezdxf 按各自许可分发

完整声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 更新记录

见 [CHANGELOG.md](CHANGELOG.md)。

## English summary

**Farmhouse Plan → Render** converts a farmhouse plan-atlas PDF into a Cycles render on your own machine. The service parses the embedded scene, supports eight architectural styles and five camera presets, and renders PNG plus optional GLB through a local Blender installation. Use it from the browser, the REST API or `render_plan.py` for batch jobs. No cloud rendering, image-generation API or API key is required. See [docs/USAGE.md](docs/USAGE.md), [docs/CONFIGURATION.md](docs/CONFIGURATION.md) and [docs/API.md](docs/API.md).


Queue five views in the browser or add editable cameras in Blender. A Codex skill and a local runner are included. Use the bundled sample to check compatibility.
