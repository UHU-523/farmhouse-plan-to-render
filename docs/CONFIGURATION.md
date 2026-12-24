# 配置说明

本文说明 `farmhouse-plan-to-render` 的全部运行配置：Web 服务、Blender 定位、渲染超时、默认档位和输出保留数量。

## 1. 配置文件位置与优先级

应用按以下优先级读取配置（后者覆盖前者）：

1. 内置默认值
2. 项目根目录的 `config.json`（可用 `PLANRENDER_CONFIG` 环境变量或 `--config` 指定其他路径）
3. `PLANRENDER_*` 环境变量
4. 命令行参数（`--host` / `--port` / `--open` / `--no-open` / `--config`）

`config.json` 必须是合法 JSON；无法解析或值超范围时，启动时会打印原因并退出。从模板开始：

```powershell
Copy-Item config.example.json config.json
notepad config.json
```

`config.json` 已加入 `.gitignore`，不会被提交。

## 2. 配置项

| 键 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `host` | string | `127.0.0.1` | Web 服务监听地址。本机保持 `127.0.0.1`；局域网共享可设 `0.0.0.0`。 |
| `port` | integer | `8771` | Web 端口，0–65535；0 表示自动分配。固定端口被占用时会顺序尝试后 10 个端口。 |
| `open_browser` | boolean | `true` | 启动后是否自动打开浏览器。 |
| `allow_remote` | boolean | `false` | 是否允许非本机 Host / 跨源请求。仅可信网络使用。 |
| `max_upload_mb` | integer | `16` | 上传 PDF 大小上限，1–512 MiB。 |
| `blender_exe` | string | `""` | `blender.exe` 绝对路径；留空时自动查找。 |
| `render_timeout_s` | integer | `900` | 单次 Blender 渲染超时（秒），30–7200。 |
| `default_quality` | string | `draft` | 页面与 CLI 的默认渲染档位：`draft` / `standard` / `high`。 |
| `max_keep_renders` | integer | `100` | `output/renders/` 中保留的最新渲染任务数（PNG/GLB 成对清理）。 |

### 渲染档位

档位定义在 `render_service.py` 的 `QUALITIES`：

| 键 | 名称 | 分辨率 | Cycles 采样 | 默认用途 |
| --- | --- | --- | --- | --- |
| `draft` | 快速 | 960×600 | 32 | 默认档；先快速检查构图 |
| `standard` | 标准 | 1440×900 | 96 | 推荐出图，接近原始质量 |
| `high` | 高清 | 1920×1200 | 192 | 更多细节，耗时最长 |

修改档位参数或新增档位需要编辑 `render_service.py` 后重启服务。真实的 Blender 采样设置通过场景中的 `samples`、`resolution_x`、`resolution_y` 传入。

### Blender 定位

`blender_exe` 留空时，按以下顺序查找：

1. 环境变量 `BLENDER_EXE`（`blender_render.py` 直接读取）  
2. 环境变量 `PLANRENDER_BLENDER_EXE`（启动时写入 `BLENDER_EXE`）
3. `C:\Program Files\Blender Foundation\Blender *\blender.exe` 与 `C:\Program Files (x86)\...`（取版本号最大的安装）
4. `PATH` 中的 `blender`
5. 回退路径 `C:\Program Files\Blender Foundation\Blender 4.4\blender.exe`

配置文件中的 `blender_exe` 会在服务启动时写入环境变量，因此同样优先于自动查找。若手动指定，请使用绝对路径；路径含空格时 JSON 中无需特殊转义（例如 `C:\\Program Files\\Blender Foundation\\Blender 5.1\\blender.exe` 在 JSON 中写作双反斜杠）。也可以使用 `BLENDER_EXE` 环境变量，兼容原工作台的设置方式。

可用以下命令快速确认：

```powershell
.\.venv\Scripts\python.exe app.py --check
# 或
.\.venv\Scripts\python.exe render_plan.py --check
```

### 渲染超时

- 默认 900 秒；`draft` 在本机 CPU 上约十余秒，`standard` 可能需要数分钟。
- 超时后 `Blender` 进程被终止，任务状态变为 `failed`，错误信息包含“渲染超时”。
- 修改 `render_timeout_s` 对服务端所有任务生效；CLI 可用 `--timeout` 单独覆盖。

### 上传限制

- 默认 16 MiB；支持 PDF 内容大于此值时，可按需调大并重启。
- 服务端与浏览器端都会做大小检查；服务端使用 Flask `MAX_CONTENT_LENGTH` 并在超限时返回 413 JSON。

### Host 校验与局域网访问

默认只接受 Host 为 `127.0.0.1` / `localhost` / `[::1]` 的请求，并拒绝跨源请求。若把 `host` 设为非回环地址（例如 `0.0.0.0`），应用会自动放开 Host 校验以便局域网访问；建议同时显式设置 `"allow_remote": true`。

> 本工具没有用户系统或权限控制。开启局域网访问后，同网段设备可以读取页面、上传图纸并启动本机 Blender 渲染。请只在可信网络使用，不要暴露公网。

### 输出保留策略

- 渲染结果位于 `output/renders/<id>.png` 和同名的 `.glb`。
- 服务启动时与每次成功渲染后，按任务维度保留最新 `max_keep_renders` 个；更早的 PNG/GLB 成对删除，并清理对应内存元数据。
- 若需要长期保存，请下载到其他目录，或调大保留数量。
- `output/` 与 `renders/` 已加入 `.gitignore`。

## 3. 环境变量

| 环境变量 | 对应配置 / 作用 |
| --- | --- |
| `PLANRENDER_CONFIG` | 配置文件路径 |
| `PLANRENDER_HOST` | `host` |
| `PLANRENDER_PORT` | `port` |
| `PLANRENDER_OPEN_BROWSER` | `open_browser` |
| `PLANRENDER_ALLOW_REMOTE` | `allow_remote` |
| `PLANRENDER_MAX_UPLOAD_MB` | `max_upload_mb` |
| `PLANRENDER_BLENDER_EXE` | `blender_exe` |
| `BLENDER_EXE` | 直接传给渲染管线的 Blender 路径；兼容原工作台 |
| `PLANRENDER_RENDER_TIMEOUT_S` | `render_timeout_s` |
| `PLANRENDER_DEFAULT_QUALITY` | `default_quality` |
| `PLANRENDER_MAX_KEEP_RENDERS` | `max_keep_renders` |

PowerShell 示例：

```powershell
$env:PLANRENDER_BLENDER_EXE = 'C:\Program Files\Blender Foundation\Blender 5.1\blender.exe'
$env:PLANRENDER_DEFAULT_QUALITY = 'standard'
$env:PLANRENDER_PORT = '8780'
.\.venv\Scripts\python.exe app.py --no-open
```

## 4. 命令行参数

### Web 服务 `app.py`

```text
python app.py [--config PATH] [--host HOST] [--port PORT]
              [--open | --no-open] [--check] [--version]
```

| 参数 | 说明 |
| --- | --- |
| `--config PATH` | 指定配置文件 |
| `--host HOST` | 覆盖监听地址 |
| `--port PORT` | 覆盖端口；0 为自动分配 |
| `--open` / `--no-open` | 是否打开浏览器 |
| `--check` | 检查依赖、Blender、示例和数据后退出 |
| `--version` | 打印版本 |

### 命令行渲染 `render_plan.py`

```text
python render_plan.py <plan.pdf> [--config PATH] [--style STYLE]
                      [--view VIEW] [--quality QUALITY]
                      [--remove-furniture] [--no-glb]
                      [--out PATH] [--timeout SECONDS]
                      [--blender PATH] [--check] [--version]
```

| 参数 | 说明 |
| --- | --- |
| `<plan.pdf>` | 输入平面图 PDF |
| `--style` | 建筑风貌；省略时使用图纸原始风貌 |
| `--view` | `southeast` / `aerial` / `south` / `west` / `southwest` |
| `--quality` | `draft` / `standard` / `high`；省略时用配置的 `default_quality` |
| `--remove-furniture` | 不把图纸家具组带入渲染（默认保留） |
| `--no-glb` | 不导出 GLB |
| `--out` | 把 PNG 复制到指定路径；GLB 复制到同名的 `.glb` |
| `--timeout` | 覆盖 Blender 超时 |
| `--blender` | 覆盖本次 Blender 路径 |
| `--check` | 检查 Blender 和可用选项后退出 |

`render_plan.py` 支持 `--config`；未显式给 `--style` 时使用图纸原始风貌，与配置中的默认档位等不冲突。

## 5. 数据与贴图目录

| 路径 | 说明 |
| --- | --- |
| `data/03_规则库/新街街道_v1.json` | 解析核心导入时读取的规则 |
| `data/01_规范法规与数据/` | 来源索引、属地资料与案例索引 |
| `data/02_地块与现场/.../首版_区域参考/` | 区域气象 / 地形参考 |
| `src/assets/administrative/` | 行政区划快照及其许可 |
| `assets/textures/` | Blender 材质贴图（Plaster007、Bricks059、Tiles074） |

请保留这些目录和文件名；缺失时解析或渲染材质可能失败。

## 6. 配置示例

### 默认本机体验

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

### 固定 Blender 路径并默认标准档

```json
{
  "host": "127.0.0.1",
  "port": 8771,
  "open_browser": true,
  "allow_remote": false,
  "max_upload_mb": 32,
  "blender_exe": "C:\\Program Files\\Blender Foundation\\Blender 5.1\\blender.exe",
  "render_timeout_s": 1200,
  "default_quality": "standard",
  "max_keep_renders": 50
}
```
