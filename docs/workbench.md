# 闲鱼搬运工作台 · 使用文档

> 更新：2026-12-01
> 定位：本机单人使用的可视化工作台 —— 从**一个人的闲鱼主页**采集商品，勾选后**批量发布到自己的店铺**。
> 状态：可用（已完成真机验证：扫码登录、采集、发布、自检、失败回滚）。

---

## 1. 这是什么

一条本地流水线，由三部分组成：

1. **前端工作台**（`web/`，Vite + React + TypeScript）
2. **本地后端**（`scripts/serve_workbench.py`，Python 标准库 + requests，零新增依赖）
3. **采集 CLI**（`scripts/collect_user_items.py`，可独立导出 CSV/JSON）

流程：

```
主页链接 → 采集列表(第 1–50 页) → 页面勾选(≤50) → 逐条发布 → 自检 → 失败自动下架 → 报告

本地 PDF 文件夹 → 提取书目/封面 → 生成标题描述 → 页面勾选 → 预检 → 逐条发布 → 自检/回滚 → 报告
```

两种模式共用同一套登录态、模板发布、自检与回滚链路，页面顶部「主页采集搬运 / 本地资料上架」切换。

**仅本机使用**：后端只监听 `127.0.0.1`、无鉴权。不要用 `--host 0.0.0.0` 暴露到局域网/公网，否则任何能访问它的人都能用你的登录态操作账号。

---

## 2. 架构

```
浏览器  http://localhost:5180            （Vite dev server，5173 被占用时本项目固定 5180）
   │      /api  →  Vite proxy
   ▼
Python  http://127.0.0.1:5190            （scripts/serve_workbench.py）
   ├─ 扫码登录：passport 二维码 → 轮询状态 → 换登录态 → 写 data/session.json
   ├─ 采集：mtop.idle.web.xyh.item.list 分页 → 卡片列表（标题/价格/首图/状态）
   └─ 发布：item.detail → 图片下载 → upload_media → idleitem.publish → 自检 → 失败 downshelf
```

关键点：

- 标题展示/上架依赖平台行为：`titleDescSeparate=false` 时**标题取描述第一行**，后端已保证「描述首行 = 标题」。
- 平台标题上限约 30 字，后端会先截断；若平台仍截断且是前缀，判定成功并在报告里标注。
- 每次 mtop 请求遇到 `TOKEN_EMPTY / TOKEN_EXOIRED` 会自动换 token 重发（最多 2 次）。

---

## 3. 环境要求

| 项 | 要求 | 本机实测 |
|---|---|---|
| 系统 | Windows 10/11 | Windows |
| Python | 3.9+（推荐 `py -3.13`），需 `requests` | Python 3.13.1 / requests 2.32 |
| Node.js | 20+ | v24.14.0 |
| npm | 随 Node | 11.12.0 |
| 浏览器 | Chrome/Edge 最新 | — |

前端依赖首次需要安装：`cd web; npm install`（启动脚本会在缺 `node_modules` 时自动安装）。

---

## 4. 一键启动 / 停止

### 推荐：双击

双击 `scripts\start_workbench.bat`。

### 命令行

```powershell
# 启动（后端隐藏运行、前端新开窗口）
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start_workbench.ps1

# 停止（按端口结束进程）
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start_workbench.ps1 -Stop

# 自定义端口
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start_workbench.ps1 -BackendPort 5190 -FrontendPort 5180
```

脚本行为：清理旧端口 → 启动后端（日志 `data/backend_*.log`）→ 启动前端（新窗口）→ 轮询健康检查 → 打印地址与登录状态。

成功输出示例：

```
  [OK] 后端 API : http://127.0.0.1:5190  (已登录：xy693055875601)
  [OK] 工作台   : http://localhost:5180/
```

### 手动启动（排查用）

```powershell
# 终端 1：后端（前台，可直接看日志）
py -3.13 scripts\serve_workbench.py --port 5190

# 终端 2：前端
cd web
npm run dev
```

> 注意：`start_workbench.ps1` 必须是 **UTF-8 with BOM**（Windows PowerShell 5.1 会按 ANSI 读无 BOM 文件，中文会导致语法错误）。仓库里的文件已带 BOM，编辑时别把 BOM 去掉。

---

## 5. 首次使用与登录

1. 打开 http://localhost:5180/
2. 顶栏应显示「**真实后端**」；若显示「MOCK 数据」= 后端没起来（见第 10 节排查）
3. 未登录时页面显示登录卡片 → 点「生成登录二维码」
4. 手机闲鱼 App → 左上角「扫一扫」→ 扫码 → 手机上点「确认登录」
5. 成功后顶栏显示昵称；会话写入 `data/session.json`（已 gitignore）
6. **会话过期**（数天到数周）时：健康检查会返回未登录 → 页面自动回到登录卡片，重新扫码即可

---

## 6. 使用流程

### 6.1 采集

1. 采集区粘贴目标用户主页链接（含 `userId`），例如：
   `https://www.goofish.com/personal?spm=...&userId=2221071104035`
2. 点「开始采集」，进度条实时更新（每页 20 条）
3. 平台限制：**最多约 50 页（750–1000 条）**，到上限会停止并显示黄色警告，已拉到的会保留

### 6.2 采集结果

- 每页 **50 条**，支持关键词筛选（标题/商品 ID）
- 排序：点击「想要」或「上架时间」表头切换升降序；**Shift + 点击另一列**追加次级排序，最多 2 列
- 勾选：逐条勾选 / 全选本页 / 清空；**单批最多 50 条**（超过时发布按钮不可点，并显示耗时预估）
- 预览：右侧抽屉（当前为占位详情，见第 9 节限制）

### 6.3 发布

1. 点「发布选中（N）」→ 二次确认（大批量会显示预计耗时）
2. 后端逐条执行：拉详情 → 下载图片 → 上传图片 → 发布 → 自检
3. 自检规则：标题一致（或平台截断后为前缀）且状态不是 `-2 已下架`；失败自动下架回滚
4. 页面上状态实时刷新：`排队中 / 拉取详情 / 下载图片 / 上传图片 / 发布中 / 自检中 / 已发布 / 已回滚 / 失败`
5. 完成后可「导出报告 JSON」

> 发布后刷新/关闭页面不会中断后端任务；重新打开页面会自动恢复正在进行的发布进度。

### 6.4 本地 PDF 资料上架

**适用**：手上是 PDF 书库，要批量生成虚拟资料商品并上架。

1. **选资料库**：填 PDF 文件夹路径 → 点「扫描」。扫描只读本地文件，不访问闲鱼。
2. **提取书目与封面**（可选）：点「一键提取书目与封面」，后台用 `uv` 自动安装 `pymupdf` 并运行 `scripts/pdf_batch_extract.py`，生成：
   - `提取内容/books.json`、`提取内容/处理报告.json`
   - `提取内容/<文件名>_首页.jpg`、`_预览_01.jpg`、`_内容简介.jpg`、`_目录_01.jpg` 等
   - 文字版 PDF 几秒；扫描版只 OCR 前 6 页（版权页/目录都在这里），每本约 1 分钟
   - 找不到独立简介/目录页时，会自动导出 4 张正文预览图当商品图；OCR 失败也会保留封面和预览图
3. **设置模板商品**：选择你**已成功发布**的虚拟资料商品（界面会自动列出你的在售商品，也可直接粘贴 itemId）。模板决定类目、属性、地址、运费；标题/描述/价格/图片会被替换。
4. **调整清单**：逐条修改标题（≤30 字）、价格、描述；「缺图/异常」的条目需要先补提取。
5. **预检**：勾选后点「预检」，检查标题长度、价格区间、封面是否存在、模板是否可读取；全部通过后再发布。
6. **发布**：二次确认后逐条上传图片 → 发布 → 自检；失败自动下架回滚，结果写入 `data/local_publish_report_*.json`。

**标题/描述生成规则**：

- 标题 = `书名 + 空格 + 标题后缀`（默认 `PDF电子版`），总长超过 30 字时只保留书名并提示
- 描述由模板生成，占位符：`{书名}`、`{信息行}`（作者/字数/定价，识别不到的行会省略）
- 默认描述模板可在 `data/local_config.json` 修改，字段 `descTemplate`

**注意**：

- 单批 ≤ 50 条；发布间隔默认 6 秒（可改），实际会额外加 0–2 秒随机间隔
- 默认价格只影响新扫描的草稿；已扫描条目请在表格里逐条改价
- 虚拟资料是否允许 PC 端发布取决于账号与类目；若平台返回限制，先手动发布一条确认链路
- 只上架你有权销售的资料；扫描版书籍、网盘资源合集存在版权与平台合规风险

### 6.5 自动发货（付款后自动发网盘链接）

**适用**：虚拟资料卖出后，买家付款 → 自动把对应的夸克/网盘链接发到买家会话。

**配置**：

1. 准备夸克「分享结果导出」CSV，列至少包含：`分享名`、`分享地址`、`提取码`（提取码可空）；带 `创建分享状态` 列时，非「成功」的行会被跳过。
2. 导入链接（两种方式，结果都写进 `data/delivery_links.json`）：
   - **工作台界面（推荐）**：「自动发货」卡片 →「导入分享 CSV」→ 选文件。完成后提示「新增 N，更新 M，跳过 K，现共 L 条链接」，被跳过的行会折叠列出原因。合并语义：同名分享覆盖链接，其余已有链接保留；提取码留空不覆盖旧值。
   - **命令行**：

```powershell
py -3.13 scripts\auto_delivery.py --import-csv "C:\Users\你\Desktop\J_艺术\分享结果导出-xxx.csv"
```

3. 打开工作台 →「本地资料上架」→「自动发货」卡片 →「开启自动发货」。

**执行链路**：

```
每 10 秒轮询 mtop.taobao.idle.trade.merchant.sold.get
  → 只看 paySuccessTime 非空、orderStatus=待发货、未退款的订单
  → itemId 精确匹配 delivery_links.json 的 items，否则按商品标题匹配
  → WebSocket 建单聊会话 → 发送网盘链接
  → orderId 写入 delivery_state.json 去重；delivery_log.jsonl 留痕
```

**文件**：

| 文件 | 作用 |
|---|---|
| `data/delivery_links.json` | 链接库、已关联商品、`enabled` 开关、消息模板 |
| `data/delivery_state.json` | 已处理订单（按 orderId 去重，防止重复发送） |
| `data/delivery_log.jsonl` | 每次检测/发送的完整记录 |

**注意**：

- 只有付款且状态为「待发货」的订单才会触发；拍下未付款不会发。
- 商品没有匹配到链接时只记「缺链接」，不会乱发。
- 自动发消息不等于平台「发货」，订单状态仍需你手动处理（或后续接发货接口）。
- 默认开关在 `delivery_links.json` 的 `enabled`；后台启动时会按这个值决定是否自动运行。
- 建议先用小号下一单测试；批量启用前确认消息文案和链接权限（夸克链接有效期）。

---

## 7. 后端 API 一览（本机调试用）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | `{ok, loggedIn, hasCookies, nickname, unb}`；`loggedIn` 是**真实校验**（会调用一次需登录接口，30s 缓存） |
| POST | `/api/login/qr` | 生成二维码，返回 `{codeContent, phase}`（前端渲染成二维码） |
| GET | `/api/login/status` | 扫码状态：`logged_out / qr_pending / scanned / confirmed / logged_in / expired` |
| POST | `/api/logout` | 清会话 + 删 `data/session.json` |
| POST | `/api/collect` | body `{profileUrl \| userId}`，启动后台采集，返回 `{started, userId}` |
| GET | `/api/collect/status` | `{status, fetched, total, warning?, error?, items?}`（`items` 仅在 done 时返回） |
| POST | `/api/publish` | body `{items:[{key,sourceItemId,title,priceYuan,statusLabel}], intervalSeconds}`，返回 `{started, count}` |
| GET | `/api/publish/status` | `{status, order, results, summary, error?}` |
| POST | `/api/local/scan` | body `{folder}`；扫描 PDF 文件夹，返回草稿 + `config` |
| GET | `/api/local/status` | 当前资料库草稿、配置、提取与发布状态 |
| POST | `/api/local/extract` | body `{folder}`；后台运行 PDF 提取 |
| GET | `/api/local/extract/status` | `{status, folder, lines, error, progress}` |
| GET | `/api/local/templates` | 自己的在售商品（最多 100 条），用于选模板 |
| POST | `/api/local/config` | body `{config}`；保存模板/默认价/间隔/标题后缀/描述模板 |
| POST | `/api/local/preflight` | body `{items, templateItemId}`；只读预检 |
| POST | `/api/local/publish` | body `{items, templateItemId, intervalSeconds, dryRun?}` |
| GET | `/api/local/publish/status` | 本地资料发布进度与逐条结果 |
| GET | `/api/local/image?path=…` | 读取当前资料库 `提取内容/` 下的封面图（仅本机） |
| GET | `/api/auto/status` | 自动发货开关、运行状态、链接数、最近处理记录 |
| POST | `/api/auto/toggle` | body `{enabled}`；开启/关闭自动发货 |
| POST | `/api/auto/check` | body `{dryRun}`；立即检查一次（`dryRun=true` 只记录不发送） |
| POST | `/api/auto/interval` | body `{seconds}`；调整轮询间隔 |
| POST | `/api/auto/import` | body `{name, text}`；导入夸克分享 CSV 文本，返回 `{added, updated, skipped, total, linkCount, problems}` |

约束：

- 单批发布 ≤ **50** 条（后端也会校验）
- 采集/发布需要有效登录态，否则 `401 登录态已过期，请重新扫码登录`
- 同一时间只允许一个采集任务 / 一个发布任务，重复启动返回 `409`

---

## 8. 目录与运行时数据

```text
scripts/
  serve_workbench.py       # 本地后端（登录/采集/发布/本地资料库/自动发货）
  local_library.py         # 本地 PDF 扫描、草稿生成、批量发布
  auto_delivery.py         # 付款后自动发货（订单轮询 + WebSocket 发消息）
  im_watch.py              # IM 只读观察器（排查付款/订单消息）
  pdf_batch_extract.py     # PDF 书目/封面提取（uv 内联依赖）
  start_workbench.ps1      # 一键启停（UTF-8 BOM）
  start_workbench.bat      # 双击入口
  collect_user_items.py    # 独立采集 CLI（可导出 CSV/JSON）
web/                       # 前端工程（Vite + React + TS）
  src/                     # 页面、组件、mock、api client
  dist/                    # npm run build 产物
data/                      # 运行时数据（已 gitignore）
  session.json             # 登录会话（敏感，勿提交）
  local_config.json        # 模板商品/默认价/描述模板
  local_publish_report_*.json  # 本地资料发布报告
  delivery_links.json      # 自动发货链接库 + 商品映射 + 开关
  delivery_state.json      # 已处理订单（去重）
  delivery_log.jsonl       # 自动发货日志
  im_watch.jsonl           # IM 观察日志
  backend_out.log / backend_err.log
  user_items_<userId>_<时间>.csv / .json   # 采集 CLI 的历史导出
```

---

## 9. 平台边界与已知限制（重要）

| 限制 | 说明 / 现状 |
|---|---|
| 采集页数上限 | 约 50 页（750–1000 条），之后 `FAIL_BIZ_FORBIDDEN`；已做优雅降级（保留 + 警告） |
| 标题长度 | 平台约 30 字；后端先截断，平台再截断且为前缀时判成功并标注 |
| 单批发布 | 最多 50 条（前后端双重校验） |
| 无取消 | 发布任务一旦开始不能中途停止（线程不可中断） |
| 无失败重试队列 | 失败条目需重新勾选发布 |
| 详情预览 | 目前是占位数据；真实描述需后续接 `/api/detail` |
| 想要数 / 上架时间 | 列表接口不保证返回；真实数据下可能显示 `—`，排序对这些行为无效 |
| 已下架商品 | 平台无删除接口，回滚/下架的商品需在 App「已下架」里手动删除 |
| 平台清理风险 | 实测中已出现部分搬运商品从在售列表消失（平台侧清理/风控） |
| 合规风险 | 搬运他人商品图片/文案存在盗图、重复铺货风险，由使用者自行承担 |
| 本地资料发布 | 依赖你自己的虚拟商品模板；账号被限制时 `prepublish.check` 会提前拦截 |
| PDF 提取 | 扫描版只 OCR 前 6 页；OCR 服务偶发超时会自动重试 1 次并保留封面/预览图 |
| 虚拟资料版权 | 只上架你有权销售的资料；扫描版书籍、网盘资源合集存在侵权风险 |
| 自动发货接口 | 依赖 `merchant.sold.get` 与 WebSocket 发送链路；平台改版可能失效 |
| 自动发消息 ≠ 发货 | 发送链接不会改变订单「待发货」状态，仍需手动发货或另接发货接口 |
| 消息风控 | 短时间大量自动消息可能触发限制；只对已付款订单发送，间隔默认 10 秒 |
| 链接有效期 | 夸克分享链接可能失效/被取消，卖出前先抽查 |

---

## 10. 故障排查

| 现象 | 排查 / 处理 |
|---|---|
| `http://localhost:5180/` 打不开 | 前端没起来：看启动脚本新开的 npm 窗口，或重新跑启动脚本 |
| 页面顶栏显示「MOCK 数据」 | 后端不可达：访问 `http://127.0.0.1:5190/api/health`；看 `data/backend_err.log` |
| `health.loggedIn=false` 且 `hasCookies=true` | 登录态过期 → 页面重新扫码 |
| 采集/发布返回 401 | 同上，重新扫码 |
| 发布提示「单批最多 50 条」 | 减少勾选数量 |
| 采集停在 ~750–1000 条 | 平台页数上限，属正常现象 |
| 发布后标题变短 | 平台标题截断；报告里会有「平台把标题截断为 N 字」标注 |
| 端口被占用 | 启动脚本会自动清理；也可 `Get-NetTCPConnection -LocalPort 5190` 查 PID 后结束 |
| 启动脚本报语法错/中文乱码 | `.ps1` 被存成了无 BOM 的 UTF-8 → 重新保存为 UTF-8 with BOM |
| 发布后刷新页面进度消失 | 已支持恢复；若仍未恢复，检查后端是否被重启（重启会丢内存任务） |
| 本地扫描提示「目录不存在」 | 填写的是文件夹而不是 PDF 文件；Windows 路径可直接粘贴，支持中文 |
| 一键提取报「未找到 uv」 | 安装 uv，或手动运行 `uv run scripts/pdf_batch_extract.py <文件夹>` |
| 扫描后条目显示「缺图/异常」 | 先执行一键提取；或检查 `提取内容/` 下图片名是否与 PDF 主文件名一致 |
| 本地发布提示「请先选择模板商品」 | 在「② 发布设置」里选择一条已成功发布的虚拟资料商品 |
| 本地发布按钮不可点 | 未登录 / 未勾选 / 未选模板 / 已有发布任务在运行 |
| 自动发货显示「缺链接」 | 该商品没有匹配到链接：导入 CSV，或检查商品标题与链接库标题 |
| 自动发货显示「发送失败」 | 看 `data/delivery_log.jsonl` 的 error；常见为登录态过期或建会话超时 |
| 自动发货「已发送，未等到回显」 | 消息已发出但 10 秒内没抓到服务端回执；到买家会话确认，不会重复发送 |
| 开启后没有检查记录 | 确认本地后端在运行；点「立即检查并发送」手动触发一次 |

---

## 11. 开发与测试

```powershell
cd web
npm test        # 17 个单测：分页 / 多列排序
npm run build   # tsc --noEmit + vite build
```

后端语法检查：

```powershell
py -3.13 -m py_compile scripts\serve_workbench.py
```

---

## 12. 变更记录

| 阶段 | 内容 |
|---|---|
| 阶段 1 | 采集 CLI（脚本 + 60 单测 + 集成测试）、1000 条真实数据导出 |
| 阶段 2 | 发布链路探针：单条真机发布 → 自检 → 下架；确认标题/类目/图片/地址链路 |
| 阶段 3 | Vite + React + TS 工作台（mock 数据） |
| 阶段 4 | 本地后端 `serve_workbench.py`；前端接真实后端（扫码登录 / 采集 / 发布） |
| 阶段 5 | 修复：发布 key 依赖采集状态、长标题误回滚、Cookie 域名冲突、会话过期误报 |
| 阶段 6 | 单批上限 5 → 50；发布进度刷新恢复；一键启动脚本 |
| 阶段 7 | 收尾文档（本文件，2026-12-01）；README 增加入口 |
| 阶段 8 | 本地 PDF 资料上架：扫描 / 一键提取 / 结构化草稿 / 模板发布 / 预检（2026-12-06） |
| 阶段 9 | 自动发货：已售订单轮询 / 链接库 CSV 导入 / WebSocket 发链接 / 去重与日志（2026-12-06） |
