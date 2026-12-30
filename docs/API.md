# API 参考

服务默认监听 `http://127.0.0.1:8771`。所有接口都是本地同源访问，不需要 API Key。渲染是异步任务：先提交，再轮询状态。

## 接口一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/` | Web 工作台页面 |
| GET | `/api/health` | 服务、Blender 与可选 UI 配置 |
| GET | `/api/sample` | 下载内置示例 PDF |
| POST | `/api/analyze` | 解析 PDF 并返回摘要 |
| POST | `/api/model` | 返回完整解析结果与实测几何（插件用） |
| POST | `/api/render` | 解析 PDF、验证参数、排队渲染 |
| GET | `/api/render/status/<id>` | 查询渲染任务状态与结果 |
| GET | `/renders/<id>.png` | 读取渲染 PNG |
| GET | `/renders/<id>.glb` | 读取导出的 GLB（如启用且导出成功） |
| GET | `/assets/*` | 前端静态资源 |

## GET `/api/health`

用于页面初始化与 Blender 状态显示。响应示例：

```json
{
  "service": "farmhouse-plan-to-render",
  "version": "1.2.2",
  "features": ["plan-pdf-to-render", "model-geometry", "blender-addon"],
  "blender": {
    "found": true,
    "path": "C:\\Program Files\\Blender Foundation\\Blender 5.1\\blender.exe",
    "error": null
  },
  "styles": [
    { "key": "xinzhongshi", "label": "新中式 · 浅墙深框", "wall": "#f0eee8", "roof": "#33363b" }
  ],
  "views": [
    { "key": "southeast", "label": "东南主视角" }
  ],
  "qualities": [
    { "key": "draft", "label": "快速", "width": 960, "height": 600, "samples": 32, "hint": "默认档，先快速看构图" }
  ],
  "default_quality": "draft",
  "sample_available": true,
  "max_upload_mb": 16
}
```

`blender.found=false` 时，`blender.error` 会说明找不到可执行文件；此时 `/api/render` 返回 503。

## POST `/api/analyze`

解析 PDF 并返回摘要，不启动 Blender。请求为 `multipart/form-data`：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `file` | 是 | 方案图集 PDF |

响应示例：

```json
{
  "summary": {
    "file": "sample-plan.pdf",
    "floors": 2,
    "room_count": 21,
    "site": { "width_m": 16.0, "depth_m": 17.0 },
    "building": { "width_m": 12.0, "depth_m": 9.0 },
    "ridge_m": 7.9,
    "eave_m": 6.4,
    "original_style": "suzhou",
    "original_style_label": "苏式园林 · 粉墙黛瓦",
    "can_preview": true,
    "page_binding": true,
    "mode": "measured",
    "measured_exact": true,
    "warnings": ["…"]
  }
}
```

> 与 3D 项目不同，这里**不返回几何网格**，只返回摘要，避免网页端传输大 JSON；需要完整几何请使用 `POST /api/model`。

错误：

| HTTP | 触发条件 |
| --- | --- |
| 400 | 缺少文件或文件为空 |
| 403 | 跨源调用 |
| 413 | 超过 `max_upload_mb` |
| 422 | PDF 解析失败或不受支持 |

## POST `/api/model`

返回完整解析结果和实测几何，供 Blender 插件等本地客户端使用；**不启动 Blender**。请求为 `multipart/form-data`：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `file` | 是 | 方案图集 PDF |
| `preview_style` | 否 | 8 个风格键之一；按指定风貌重算几何 |

成功返回 200，结构与 3D 项目的 `/api/3d/parse` 响应一致，主要字段：

| 字段 | 说明 |
| --- | --- |
| `style_key` | 实际使用的风貌键 |
| `floors` | 楼层数 |
| `page_binding` | 页面证据绑定是否通过 |
| `room_schedule` | 房间清单（若图纸提供） |
| `measured.exact` | 是否为精确实测几何 |
| `measured.angle` | 图纸角度（度），插件导入时需应用 |
| `measured.meshes` | 构件数组，每项含 `name`、`mat`、`level`、`v`（顶点 XYZ，米）和 `f`（三角面索引） |
| `measured.trees` | 树木数组，每项为 `[x, y, scale]` |
| `measured.warnings` | 解析警告 |

Blender 插件先调用 `/api/model` 获取这些网格，再在 Blender 内创建原生网格和材质。错误响应与 `/api/analyze` 相同；指定 `preview_style` 但图纸没有可重算的风貌参数时返回 422。

## POST `/api/render`

请求为 `multipart/form-data`：

| 字段 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- |
| `file` | 是 | — | 方案图集 PDF |
| `style` | 否 | `xinjie` | 8 个风格键之一 |
| `view` | 否 | `southeast` | 5 个视角键之一 |
| `quality` | 否 | 配置 `default_quality` | `draft` / `standard` / `high` |
| `remove_furniture` | 否 | `0` | `1` 时移除图纸中 `Furniture` 组 |
| `export_glb` | 否 | `1` | `1` 时导出 GLB；`0` 只生成 PNG |

成功返回 200，任务已入队：

```json
{
  "job_id": "0b4ed94af73c4dab8cddf90ca5ee3d9d",
  "status_url": "/api/render/status/0b4ed94af73c4dab8cddf90ca5ee3d9d",
  "meta": {
    "mode": "measured",
    "style": "xinjie",
    "style_label": "江南 · 木构披檐",
    "view": "southeast",
    "view_label": "东南主视角",
    "quality": "draft",
    "quality_label": "快速",
    "width": 960,
    "height": 600,
    "samples": 32,
    "remove_furniture": false,
    "export_glb": true,
    "style_fallback": null,
    "summary": { "…": "同 /api/analyze 的 summary" }
  }
}
```

服务端会在返回前完成 PDF 解析和场景构建，实际渲染在后台单队列中进行。错误：

| HTTP | 触发条件 |
| --- | --- |
| 400 | 缺少文件 / 文件为空 |
| 403 | 跨域 |
| 413 | 超过上传上限 |
| 422 | PDF 解析失败、未知风格/视角/档位、几何为空 |
| 503 | 找不到 Blender；此时不会创建任务 |

## GET `/api/render/status/<job_id>`

`job_id` 必须是 32 位十六进制任务号。状态值：

| `status` | 说明 |
| --- | --- |
| `queued` | 已入队，等待 Blender 进程 |
| `running` | Blender 正在渲染 |
| `done` | 完成；`url` 有 PNG 路径，`glb_url` 可能为空 |
| `failed` | 失败；`error` 包含原因 |

响应会扁平合并任务元数据、时间信息和结果地址：

```json
{
  "id": "0b4ed94af73c4dab8cddf90ca5ee3d9d",
  "status": "done",
  "url": "/renders/0b4ed94af73c4dab8cddf90ca5ee3d9d.png",
  "glb_url": "/renders/0b4ed94af73c4dab8cddf90ca5ee3d9d.glb",
  "error": null,
  "file": "sample-plan.pdf",
  "style_label": "江南 · 木构披檐",
  "view_label": "东南主视角",
  "quality_label": "快速",
  "width": 960,
  "height": 600,
  "elapsed_s": 12.1,
  "queued_at": 1798120000.0,
  "finished_at": 1798120012.1,
  "mode": "measured",
  "export_glb": true,
  "summary": { "…": "…" }
}
```

- 未知任务号返回 404。
- 任务状态只保存在内存，服务重启后查询会返回 404；结果文件保留在磁盘。
- 任务完成后会触发 `max_keep_renders` 清理；被清理的旧文件再访问会返回 404。

## GET `/renders/<filename>`

- 文件名必须是 `<32 位十六进制>.<png|glb>`。
- PNG 的 MIME 为 `image/png`；GLB 一般以 `application/octet-stream` 返回，下载保存为 `.glb` 即可。
- 文件名不合法会返回 404 JSON；文件不存在或已被清理则返回 404。

## 示例

### 提交并轮询（PowerShell + curl.exe）

```powershell
$job = curl.exe -s -F "file=@samples\sample-plan.pdf" `
  -F "style=suzhou" -F "view=southeast" `
  -F "quality=draft" -F "remove_furniture=0" -F "export_glb=1" `
  http://127.0.0.1:8771/api/render | ConvertFrom-Json
$job.job_id

# 轮询直到完成
while ($true) {
  Start-Sleep -Seconds 2
  $status = curl.exe -s "http://127.0.0.1:8771/api/render/status/$($job.job_id)" | ConvertFrom-Json
  if ($status.status -in @('done', 'failed')) { $status | Format-List; break }
}
```

### 只分析

```powershell
curl.exe -s -F "file=@samples\sample-plan.pdf" http://127.0.0.1:8771/api/analyze
```

### 检查服务

```powershell
curl.exe -s http://127.0.0.1:8771/api/health
```

## 约定

- 所有 POST 均为 `multipart/form-data`；不接受 JSON。
- 渲染队列单线程；请按需提交，不要循环并发提交大量任务。
- 服务默认只接受本机回环 Host 和同源请求；跨源请求被拒绝。
- 无用户认证、无限流；不要暴露到公网。
- Blender 与 glTF 导出能力由本机安装的 Blender 决定；PNG 成功而 GLB 缺失时，任务仍算成功，只是 `glb_url` 为空。
