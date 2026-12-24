# 更新记录

## v1.1.0 — 2026-12-25

新增 Blender 插件与在线下载页。

### 新增

- **Blender 插件（v1.0.0）**：支持 Blender 4.4+ / 5.x。可从 PDF 导入分层集合和独立构件组（墙体、门窗、屋面、院落等），赋予基础材质，并按 `trees` 数据补充简化树木。
- 插件可调用本机 `/api/render` 渲染效果图，完成后自动下载 PNG、保存到 PDF 目录或指定输出目录，并在面板显示路径。
- 新增 `POST /api/model` 接口，返回完整解析结果与实测几何，供 Blender 插件和其他本地客户端使用。
- 插件构建脚本 `plugins/blender/build_addon.py`、安装说明与许可证。
- GitHub Pages 静态介绍与下载页：`https://uhu-523.github.io/farmhouse-plan-to-render/`。

### 变更

- 服务版本提升至 `1.1.0`；`/api/health` 增加 `features` 功能清单。
- README、API 文档与示例界面说明补充插件下载与安装方式。
- 测试增至 14 项。

### 测试

- Windows 11 / Python 3.12.7 / Blender 5.1.2，14 项测试通过；其中 Blender 集成测试需 `RUN_BLENDER_TESTS=1`。
- 在 Blender 5.1.2 中实际安装插件并导入示例 PDF：127 个构件组、26,348 个面、2 层 + 屋顶 + 场地；通过插件提交快速档渲染并保存 PNG。
- 新增 `/api/model` 接口测试（原图与指定风貌预览）。

## v1.0.0 — 2026-12-24

首个独立发布版本，从农房设计工作台 V19 中拆出「平面图转效果图」功能。

### 新增

- 独立 Flask 本地服务，默认地址 `http://127.0.0.1:8771/`。
- 单页 Web 工作台：上传/拖放 PDF、平面图预览、识别摘要、风格/机位/档位选择、生成记录和结果下载。
- 服务端解析与场景构建，网页 API 与 CLI 共用同一链路。
- 三档质量预设：快速 960×600/32 采样、标准 1440×900/96 采样、高清 1920×1200/192 采样。
- 可选 GLB 导出、可选移除图纸家具。
- 命令行入口 `render_plan.py`：支持风格、机位、档位、超时、Blender 路径、--out、--check。
- 配置：`config.json`、`PLANRENDER_*` 环境变量、命令行参数；支持 Blender 路径自动发现与 `BLENDER_EXE` 兼容。
- `/api/health` 返回 Blender 状态与 UI 选项；`/api/analyze`、`/api/render`、任务状态轮询与结果文件接口。
- 渲染队列支持 `queued` → `running` → `done/failed` 状态；任务结束后释放场景内存。
- 结果保留数量配置 `max_keep_renders`。
- 示例图纸、使用说明、配置说明、API 文档和 unittest 测试。

### 变更（相对于 V19 中的原功能）

- 场景构建从浏览器端收集移到服务端（`render_service.py`），网页与 CLI 一致。
- 支持按档位覆盖 Blender 的采样数与输出分辨率；原工作台为固定 1440×900/96 采样。
- 可关闭 GLB 导出。
- 独立界面、页头与本地状态展示；更适合单独发布和分享。
- 新增 `default_quality=draft` 默认档，在无 GPU 的机器上减少首次等待时间。
- 默认超时从原管线提升到 900 秒，可通过配置修改。

### 移除（与效果图无关的部分）

- 方案生成、候选比选、审图、方案展板、API 配置等页面与后端路由。
- 浏览器 3D 查看页与房间量测（改由 `farmhouse-plan-to-3d` 提供）。
- 方案展板/审图页传入的 `presentation` 渲染分支及 `villa_cycles.py` 依赖。

### 测试

- 新增 12 项 unittest：解析/摘要/场景构建、参数校验、API、错误处理，以及可通过 `RUN_BLENDER_TESTS=1` 启用的真实 Blender 集成渲染测试。

### 已知行为

- 找不到 Blender 时服务仍可启动和解析 PDF，但渲染接口返回 503，页面顶部显示未就绪。
- 渲染任务状态保存在内存中；服务重启后不保留任务状态，结果文件仍在 `output/renders/`。
- PNG 成功但 glTF 导出失败时，任务按完成处理，`glb_url` 为空。
