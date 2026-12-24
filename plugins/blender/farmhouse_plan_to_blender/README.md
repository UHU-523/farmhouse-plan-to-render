# Farmhouse Plan Tools · Blender 插件

在 Blender 里直接读取农房方案图集 PDF，生成可编辑的墙体、门窗、屋面、院落和庭院，并调用本地渲染服务生成效果图。

## 安装

1. 先下载并解压 [farmhouse-plan-to-render 完整工具](https://github.com/UHU-523/farmhouse-plan-to-render/releases/download/v1.1.0/farmhouse-plan-to-render-v1.1.0.zip)，双击 `start.cmd` 启动本地服务（默认 `http://127.0.0.1:8771`）。
2. 下载 [farmhouse-plan-to-blender-1.0.0.zip](https://github.com/UHU-523/farmhouse-plan-to-render/releases/download/v1.1.0/farmhouse-plan-to-blender-1.0.0.zip)（不要解压）。
3. Blender：`编辑 > 偏好设置 > 插件` → 右上角下拉菜单（或 `Get Extensions` 区域）选择 **Install from Disk / 从磁盘安装** → 选中 zip。
   - Blender 4.4 / 5.x 也可在 `Get Extensions` 顶部下拉菜单选择「Install from Disk…」。
4. 启用插件 **Farmhouse Plan Tools**。
5. 在 3D 视图中按 `N` 打开侧栏，切换到 **农房** 页签。

## 面板功能

### 本地服务

- 默认地址：`http://127.0.0.1:8771`。若渲染服务改了端口，在此修改。
- **检查服务**：显示服务版本与 Blender 是否被服务识别。
- **项目页**：打开在线介绍与下载页。

### 1. 导入平面图 3D

- 选择 PDF；可选择按「原图风貌」或指定 8 种风貌之一导入。
- 点击 **导入平面图到 Blender**。
- 插件会请求渲染服务的 `/api/model`，然后把实测网格创建为分层集合：
  - `场地与庭院` / `1 层` / `2 层`… 子集合
  - 每个墙体、门窗、屋面、外立面构件独立对象
  - 自动赋予基础 Blender 材质（墙、屋面、木、石、玻璃、铜等）
  - 根据 `trees` 数据补充简化树木
- 导入完成后根节点为空物体 `Farmhouse · <PDF 名>`；移动/旋转根节点即可整体调整，所有子对象随之联动。
- 颜色为按风貌映射的基础色，便于编辑；若需要照片级出图，请使用下面的「渲染效果图」（后端使用完整材质与灯光）。
- 导入使用 PDF 内嵌的实测模型；旧版/外部图进入简化几何时可能不包含完整墙体。

### 2. 用服务渲染效果图

- 该按钮调用 **本机渲染服务** 的 Blender Cycles 管线，**不会渲染或修改你在 Blender 里改过的场景**；它以原始 PDF 为准。
- 可选风貌、机位、档位、是否移除家具，以及输出目录。
- 渲染是异步任务：按钮下方会显示进度；完成后自动下载 PNG，保存到 PDF 目录（或指定输出目录），并在 Blender 中加载图像。
- 默认档位为「快速」（约十余秒）；「标准」在 CPU 上可能需要数分钟。
- 服务返回的 GLB 不在此流程中下载；如需 GLB 可使用 Web 工作台或 CLI。

## 环境

- Blender 4.4+ / 5.x（在 Blender 5.1.2 测试通过）。
- 需要本机运行 `farmhouse-plan-to-render` 服务；该服务还需要 Python + 已安装的 Blender。
- 插件本身只使用 Blender 内置 Python 标准库，不依赖第三方 Python 包。
- 验证状态：已在本机 Blender 5.1.2 中安装插件并实际导入示例 PDF（127 个构件组、26,348 个面）；通过插件提交快速档渲染并成功保存 PNG。

## 故障排查

| 现象 | 处理 |
| --- | --- |
| 提示无法连接本地服务 | 先运行完整工具里的 `start.cmd`；确认面板地址与终端打印的地址一致（默认 `8771`）。 |
| 检查服务显示「未找到 Blender」 | 服务端无法定位 Blender；在完整工具的 `config.json` 设置 `blender_exe` 后重启服务。 |
| 搜索不到「农房」页签 | 确认插件已启用；在 3D 视图按 `N`，查看侧栏标签。 |
| 导入后没有材质/贴图 | 插件只赋予基础编辑材质；照片级材质由「渲染效果图」流程生成。 |
| 渲染完成后看不到图片 | 图片保存在 PDF 同目录或输出目录；面板会显示完整路径。 |

完整使用说明与配置见主仓库的 `docs/USAGE.md` 和 `docs/CONFIGURATION.md`。
