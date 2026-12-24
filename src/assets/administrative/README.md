# 工作台行政区划快照

主快照采用中国行政区划数据集 `nbsetsail/real-china-division` 整理的民政口径 2025-12-31 年度版，许可 CC BY 4.0。工作台将两份原始 JSON 合并成保留真实代码、父节点及层级的扁平索引。港澳台仅保留省级入口。[主快照固定提交](https://github.com/nbsetsail/real-china-division/tree/d85883abd9cc0d0677fcb741142ab54fefa4502b) · [数据许可](https://github.com/nbsetsail/real-china-division/blob/d85883abd9cc0d0677fcb741142ab54fefa4502b/DATA-LICENSE.md)

东莞、中山、儋州、嘉峪关的 78 个直辖乡级条目由第二快照补充，许可 CC0 1.0。原 9 位乡级代码补三个末尾零，保留 12 位格式。第二来源的原始采集截止日未独立核实。主快照的缺项、补录上级及输入文件 SHA-256 见 `china-2025.json` 中的 `meta`。[补充快照固定提交](https://github.com/Chen-Yuanmeng/China-Administrative-Divisions/tree/a189d17addb29a568335df46c79f5a6a3c02d4f3) · [数据许可](https://github.com/Chen-Yuanmeng/China-Administrative-Divisions/blob/a189d17addb29a568335df46c79f5a6a3c02d4f3/LICENSE.md)

民政部国家地名信息库为官方查验入口。本次直接连接返回 HTTP 403，已按北京市民政局同年度公开表抽核什刹海街道代码。年内调整和未列下辖区划可手工录入，等待属地复核。工作台显示的地级或县级跳级占位没有行政代码，项目预检可保存已经匹配的真实编码。[国家地名信息库](https://dmfw.mca.gov.cn/XzqhVersionPublish.html) · [北京市民政局 2025 年行政区划](https://mzj.beijing.gov.cn/art/2026/1/26/art_9984_690896.html)

## 复现

在 `首版` 下运行。依次使用主来源的 `data/divisions_v1.json`、`data/townships_v1.json` 及补充来源的 `dist/streets.csv`。输入校验值随数据文件保存。

```powershell
python -X utf8 import_admin_divisions.py divisions_v1.json townships_v1.json streets.csv assets/administrative/china-2025.json
python -X utf8 check-address-cascade.py
python -X utf8 app.py --port 8771
```
