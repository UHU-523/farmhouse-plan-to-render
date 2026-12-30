# 使用说明

## v1.2.2 · 斜边院门和分户步道

修复斜边地块裁切后院门残留薄墙的问题。图集明确标注 120 mm 围墙预留时按图建模，旧图缺少该字段时沿用 220 mm。读取分户步道，按实际接到用地边界的路段留口。未接路的室内外空间仍需人工核对。修复了安装目录含花括号时 Blender 将路径误读为输出模板的问题。

更新后请重启本机服务，重新载入图集。既有导出的模型与图片不会被覆盖。

### 同一方案，五个视角

1. 网页载入示例，选择风貌与第一个机位。打开「五机位成套出图」，建议先用快速档确认构图。五张依次渲染，请保持页面打开。勾选 GLB 后仅首张同时导出模型。
2. 想提前结束可点「完成这张后停止」。已完成的图片留在本次生成记录，至少两张时可下载本组对照图。新一组开始前请先保存对照图。途中失败可下载已完成单图，重试会从头开始。
3. 需要手调镜头时，在 Blender 插件导入模型，选中房屋或其构件，点「补齐五个机位」。切换活动相机，检查围墙和树木遮挡，调整材质与灯光后按 F12。重复补齐会保留已调好的相机。插件调用本机服务出图时仍读取原始 PDF。

带风貌参数且有足够空间时，模型会按风格组合窗间构件、挑檐、横梁与格心。机位名称以模型局部方向为准。

### 用自然语言调用

> 用这份方案图集出正南和鸟瞰两张快速效果图，保留 GLB。

完整工具内含 [Codex Skill](../skills/farmhouse-plan-to-render/SKILL.md)。先安装本仓库的 Python 依赖。把 `skills/farmhouse-plan-to-render` 整个目录复制到 `~/.codex/skills/`，重启会话后输入 `$farmhouse-plan-to-render` 和图集路径。单独下载 Skill 也要保留完整工具，告诉助手项目根目录与 Python 环境。脚本在仓库中可直接运行，复制到外部时添加 `--project "项目根目录"`。

```bash
python -X utf8 skills/farmhouse-plan-to-render/scripts/run.py samples/sample-plan.pdf --views south aerial --quality draft --glb --out two-views
```

使用新输出路径。脚本会在文件已存在或解析失败时停止。

本文说明如何安装 Blender、启动 `farmhouse-plan-to-render`、通过网页或命令行把平面图 PDF 转成效果图。

![效果图工作台](screenshots/workspace.png)

## 1. 先安装 Blender

本工具本身由 Python 运行，但图像渲染依赖本机安装的 **Blender 4.4+ 或 5.x**（在 Blender 5.1.2 测试通过）。

1. 从 https://www.blender.org/download/ 下载并安装 Blender；
2. 默认安装到 `C:\Program Files\Blender Foundation\Blender <版本>\` 即可被自动发现；
3. 如果安装在自定义目录，在 `config.json` 中设置：

   ```json
   {
     "blender_exe": "D:\\Tools\\Blender\\blender.exe"
   }
   ```

   或设置环境变量 `PLANRENDER_BLENDER_EXE`（也兼容 `BLENDER_EXE`）。

确认 Blender 可用：

```powershell
.\.venv\Scripts\python.exe app.py --check
```

应看到 `OK    Blender` 和实际路径。也可以在终端直接运行 `blender --version` 验证。

## 2. 启动服务

Windows 双击项目根目录的 `start.cmd`。脚本会创建 `.venv`、首次安装 Python 依赖、启动本地服务并打开浏览器。

手动方式：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py --open
```

默认地址：`http://127.0.0.1:8771/`。如果端口被占用，请以终端打印的 `Open:` 地址为准。

## 3. 用示例快速出一张图

1. 点击页面上的**「载入示例」**（左侧上传区或中间空状态卡片）。
2. 等「图纸识别结果」出现：示例为 2 层、21 个房间、院落 16.0 m × 17.0 m、建筑 12.0 m × 9.0 m，原始风貌为苏式园林。
3. 左侧会自动选中原始风貌「苏式园林 · 粉墙黛瓦」；场景进入「平面图预览」页签，可先核对原图。
4. 默认档位是**快速（draft）**；确认「保留图纸家具」和「同时导出 GLB 模型」的勾选状态。
5. 点击右上角的**「生成效果图」**（或左侧输出设置里的同名按钮）。
6. 页面显示进度：解析图纸 → 构建场景 → Cycles 渲染 → 输出图像；完成后切换到「效果图」页签并显示渲染结果。
7. 点击「下载 PNG」或「下载 GLB」保存文件；本次生成会出现在下方的「本次生成记录」中。

也可以在地址后加参数直接进入示例：

```text
http://127.0.0.1:8771/?sample=1
```

在分析完成后自动按当前设置提交渲染：

```text
http://127.0.0.1:8771/?sample=1&render=1
```

> `?render=1` 会自动调用本机 Blender。如果只是看界面或调整参数，请用 `?sample=1` 或手动点击生成。

## 4. 页面说明

### 4.1 顶部状态

- **Blender 已就绪**：绿色圆点；鼠标悬停可看到实际路径。
- **未检测到 Blender**：顶部红色状态 + 输出设置里的错误提示；此时只能上传、分析图纸，不能渲染。检查 Blender 路径后重启服务。
- **服务未连接**：本地服务未启动或地址不对。

### 4.2 左侧控制面板

#### 01 上传平面图

- 点击虚线框或把 PDF 拖入（支持拖放的浏览器）。
- 「载入示例」读取内置示例 PDF。
- 上传后显示识别结果：实测模型/简化几何、层数、房间数、院落尺寸、建筑尺寸；同时显示图纸自身带来的警告（如车位、开口待核）。
- 原始风貌会在「建筑风貌」右侧以「原图：…」显示。

#### 02 风貌与机位

**建筑风貌**（8 种）：

| 风格键 | 页面名称 | 主要特征 |
| --- | --- | --- |
| `xinzhongshi` | 新中式 · 浅墙深框 | 浅墙、深色窗框、简洁屋面 |
| `xinjie` | 江南 · 木构披檐 | 江南民居、木构、披檐 |
| `zhedong` | 浙东 · 青砖灰瓦 | 青砖墙、灰瓦 |
| `modern` | 现代 · 浅灰真石漆 | 浅灰墙体、现代线条 |
| `minnan` | 闽南式 · 红砖白石燕尾脊 | 红砖、白石、燕尾脊 |
| `huizhou` | 徽派 · 粉墙黛瓦马头墙 | 粉墙、黛瓦、马头墙 |
| `suzhou` | 苏式园林 · 粉墙黛瓦 | 粉墙黛瓦、园林元素 |
| `european` | 欧式 · 石材线脚与拱窗 | 石材线脚、拱窗 |

- 带完整内嵌模型的图纸：切换风格时后端会按风貌重新生成屋面、门廊与檐口等几何（`can_preview=true`）。
- 没有完整风貌参数时，仍可渲染，但沿用原图几何、只应用材质风格；结果元数据会显示「原图几何」。
- 后端的材质/风格定义在 `src/blender_render.py` 的 `STYLES`。

**渲染视角**（5 个预设）：

| 键 | 名称 | 方位/高度 |
| --- | --- | --- |
| `southeast` | 东南主视角 | 方位 34°、高度 27° |
| `aerial` | 鸟瞰 | 方位 40°、高度 38° |
| `south` | 正南立面 | 方位 0°、高度 6° |
| `west` | 西侧人视 | 方位 -90°、高度 10° |
| `southwest` | 西南鸟瞰 | 方位 -40°、高度 26° |

方位以图纸坐标的 +Y 为基准旋转；相机距离按院落跨度和建筑高度自动计算。

#### 03 输出设置

- **渲染档位**：快速 / 标准 / 高清，详见 §5。
- **保留图纸家具**：默认勾选。图纸中标识为 `Furniture` 的家具组会加入场景；取消勾选可去除（后端以 `remove_furniture=1` 处理）。
- **同时导出 GLB 模型**：默认勾选。取消后仍生成 PNG，状态中不再有 GLB 链接。
- **生成效果图**：提交渲染任务。右上角工具栏的同名按钮与这里完全等价，始终可见。

### 4.3 右侧舞台

- 「效果图」页签：空状态 / 渲染进度 / 结果 / 错误四种视图。
  - 进度中会显示“解析图纸、构建场景、Cycles 渲染、输出图像”四个步骤和已用时间。
  - 结果为 960×600、1440×900 或 1920×1200 的 PNG；下方渐变浮层提供下载 PNG、下载 GLB 和元数据徽标。
  - 错误视图显示 Blender 返回的失败原因，可直接点击「重新尝试」。
- 「平面图预览」页签：浏览器原生 PDF 查看器显示上传的图纸；上传后自动切到此页签，提交渲染后自动切回结果页签。
- 右上角「生成效果图」始终可见，与左侧输出设置里的同名按钮等价。
- 下方「本次生成记录」：本次页面会话中生成的缩略图（最多 12 个），点击可切回对应结果并下载。记录只保存在当前页面会话；刷新页面后记录区清空，但已生成的文件仍保留在 `output/renders/`（下载过的副本不受影响）。

![平面图预览页签](screenshots/plan-preview.png)

## 5. 渲染档位与耗时

档位参数：

| 档位 | 分辨率 | Cycles 采样 | 适合场景 |
| --- | --- | --- | --- |
| 快速 `draft` | 960×600 | 32 | 默认档，快速检查构图/风格 |
| 标准 `standard` | 1440×900 | 96 | 最终出图，接近原始工作台质量 |
| 高清 `high` | 1920×1200 | 192 | 更多细节，渲染时间最长 |

本机实测（Windows 11、Python 3.12、Blender 5.1.2、**仅 CPU**、示例图集）：

| 档位 | 耗时 |
| --- | --- |
| 快速 | 约 10–14 秒 |
| 标准 | 约 6 分钟 |
| 高清 | 未在 CPU 上完整测量，通常明显长于标准档 |

耗时取决于显卡/CPU、场景复杂度、是否存在家具组和是否导出 GLB。Blender 脚本会优先尝试 GPU，设备不可用时回退 CPU。若标准档在您的机器上太慢，可先用快速档检查，最终再切到标准档。

`render_timeout_s` 默认 900 秒，可在 `config.json` 中调大。

## 6. 输入 PDF 与结果

- 优先支持农房设计工作台导出的方案图集 PDF（含内嵌模型）；此时按真实墙、门窗、院落、屋顶渲染。
- 旧版/外部纯图形 PDF 会使用图形推断的简化几何（或简化参数），细节较少；结果中会标记「简化几何」。
- 单份 PDF 默认 16 MiB，可用 `max_upload_mb` 调大。
- 输出 PNG 为渲染图像；GLB 可在 Blender、SketchUp（支持 glTF 的版本）、三维查看器中继续查看/编辑（具体兼容性取决于目标软件）。
- 渲染结果不是施工图，不替代专业审图和现场复核。

## 7. 命令行批量渲染

不启动 Web 页面也可以渲染：

```powershell
# 使用图纸原始风貌 + 快速档
.\.venv\Scripts\python.exe render_plan.py samples\sample-plan.pdf `
  --view aerial --quality draft --remove-furniture `
  --out output\aerial.png

# 指定新中式风格 + 标准档 + GLB
.\.venv\Scripts\python.exe render_plan.py path\to\plan.pdf `
  --style xinzhongshi --view southeast --quality standard `
  --out renders\front.png
```

命令完成时会输出 PNG 和（如已生成）GLB 的绝对路径；失败时返回退出码 1 并打印原因。`--help` 可查看全部参数，详见 `docs/CONFIGURATION.md`。

## 8. 与 API 的关系

网页使用以下接口：

1. `POST /api/analyze`：上传 PDF，得到识别摘要。
2. `POST /api/render`：上传 PDF + 风格/视角/档位等，排队渲染并返回 `job_id`。
3. `GET /api/render/status/<job_id>`：轮询任务状态，直到 `done` 或 `failed`。
4. `GET /renders/<id>.png|.glb`：读取结果文件。

字段、状态码和示例见 **[API.md](API.md)**。所有接口都在本机；无用户认证，默认只接受本机同源请求。

## 9. 渲染队列与资源

- 所有渲染任务进入单工作线程队列，同一时刻只会运行一个 Blender 进程。
- 同时提交多个任务会依次排队；关掉浏览器不会终止已经开始的服务器任务（但无法再看到其进度）。
- 渲染任务状态保存在内存中，服务重启后历史任务状态丢失；结果文件仍在 `output/renders/`。
- 任务完成后会按 `max_keep_renders` 自动清理最早的结果，适合长期本地使用。

## 10. 故障排查

| 现象 | 处理 |
| --- | --- |
| 顶部显示「未检测到 Blender」 | 安装 Blender 4.4+ / 5.x；运行 `app.py --check`；在 `config.json` 设置 `blender_exe` 绝对路径后重启。 |
| `--check` 提示缺依赖 | 按 `requirements.txt` 安装；首次使用 `start.cmd` 需要联网。 |
| 渲染失败并提示超时 | 调大 `render_timeout_s`，或先改用快速档。 |
| 快速档正常、标准档很慢 | CPU 渲染的正常现象；可先用快速档校对，出图时再用标准档。 |
| 图纸分析失败 | 确认 PDF 未损坏、非加密/扫描图片；优先使用工作台导出的方案图集。 |
| 结果没有 GLB | 检查「同时导出 GLB 模型」是否勾选；Blender 的 glTF 导出失败时 PNG 仍可能成功，GLB 链接会缺省。 |
| 端口/局域网 | 见 `docs/CONFIGURATION.md` 的 host、port、allow_remote 说明。 |
| 页面停在渲染中 | 查看服务端终端是否有 Blender 错误；等待标准/高清档完成；必要时按下 Ctrl+C 重启服务。 |
| 本地 Blender 路径含空格 | 在 JSON 中使用完整路径，例如 `C:\\Program Files\\Blender Foundation\\Blender 5.1\\blender.exe`。 |

## 11. 隐私

- 上传的图纸只在当次请求中解析，不保存到服务端；渲染文件只保存在本机 `output/renders/`。
- 本工具不访问任何云端 AI 模型或图像生成 API，不需要 API Key。
- 页面与接口默认限制在本机回环；开启局域网共享前请评估风险。

## 12. Blender 插件与在线页面

- 下载 Blender 插件（`.zip`）与完整工具：[Release v1.2.2](https://github.com/UHU-523/farmhouse-plan-to-render/releases/tag/v1.2.2)。
- 插件需要本机渲染服务和 Blender 4.4+ / 5.x。安装后在 3D 视图按 `N`，打开 **农房** 侧栏，可导入 3D 场景或提交效果图渲染。
- 插件里的「渲染效果图」以原始 PDF 为准，不会渲染你在 Blender 中修改过的场景；详细步骤见 [plugins/blender/farmhouse_plan_to_blender/README.md](../plugins/blender/farmhouse_plan_to_blender/README.md)；在线介绍与下载页：<https://uhu-523.github.io/farmhouse-plan-to-render/>。
