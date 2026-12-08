# 闲鱼小批量发布（采集 → 发布 3–5 条）设计方案

> 日期：2026-11-15
> 来源：同日完成的「PC 发布链路可行性探针」+ 用户确认的范围「一次采集一个人主页下的多条商品，再小批量发布 3–5 条」
> 状态：待用户评审（评审通过后由 `docs/superpowers/plans/2026-11-15-small-batch-publish.md` 执行）

## 1. 目标与非目标

**目标**：提供两个命令行工具，串成一条流程：

1. `scripts/link_to_manifest.py`：从用户提供的**闲鱼个人主页链接**采集前 1–5 条商品（标题 / 描述 / 图片 / 价格 / 类目），下载图片并生成发布清单（manifest）。
2. `scripts/publish_batch.py`：把清单里的 1–5 条商品发布到用户自己的店铺，带预检、限速、逐条自检、失败自动下架回滚、断点续跑与批次报告。

**非目标**：

- 不做全量采集：只取主页列表默认分组的前 N 条（N ≤ 5），不翻页、不遍历全部分组。
- 不做内容改写/去重指纹：除了标题的必要规范化（去零宽字符、压成单行、超长截断并警告），不加工描述与图片。
- 不做定时任务、图形界面、多账号。
- 不做类目属性推断：类目/属性/地址/运费全部继承自模板商品。
- 不改 `src/pyxianyu/**` 库代码；只调用现成 `get_user_items` / `get_item_info` / `get_item_edit_detail` / `publish_item` / `downshelf_item` / `upload_media` / `prepublish_check` / `get_token`。
- 不提供删除商品能力（平台未在仓库中暴露删除接口）。

## 2. 已确认的平台事实（2026-11-15 探针证据）

| # | 事实 | 证据 |
|---|---|---|
| 1 | 个人主页列表接口可按 userId 拉商品卡片（匿名可读，匿名最多 50 页） | 采集脚本拉过 1000 条 |
| 2 | 商品详情接口需要登录态，返回 `itemDO.title / desc / imageInfos / categoryId / soldPrice` | 登录后取到种子商品完整详情 |
| 3 | PC 发布接口可用：`mtop.idle.pc.idleitem.publish` 返回 `SUCCESS` 并生成新 itemId | 探针发布得到 `1098348379834` |
| 4 | 发布前可用 `prepublish.check` 判断账号是否被限制 | 返回 `{"limited": false}` |
| 5 | 编辑模板只能取**自己**商品的 `editDetail`；他人商品返回 `FAIL_BIZ_USER_NOT_AUTH` | 探针实测 |
| 6 | 新会话第一次写请求会先返回 `FAIL_SYS_TOKEN_EMPTY`，重发即成功 | 首次 publish 被拒、重发后 SUCCESS |
| 7 | `titleDescSeparate=false` 时平台把**描述第一行**当标题，`itemTextDTO.title` 不生效 | 提交标题被替换为描述首行 |
| 8 | 图片需 `upload_media` 到本人账号，返回 `object.url` 与 `object.pix` | 上传返回 800×800 webp URL |
| 9 | 下架可用 `downshelf_item`，状态变 `-2 已下架`；仓库无删除接口 | 探针下架后复查 |

## 3. 内容与合规权责

- 用户已确认并接受采集/搬运内容的合规风险与后果；工具只执行用户指定的链接与数据搬运。
- 工具不内置内容改写、指纹去重、规避风控之类的策略；发布前必须走 dry-run 人工核对 + `--confirm`。
- 采集范围由用户给定（一个人主页链接、最多 5 条），工具不主动扩大采集面。

## 4. 输入契约

### 4.1 采集输入（`link_to_manifest.py`）

| 参数 | 规则 |
|---|---|
| `--profile-url` 或 `--user-id` | 必填；个人主页链接（自动解析 `userId`）或直接 userId |
| `--template-item-id` | 必填；用户自己商品的 itemId，用于取模板并校验类目 |
| `--limit` | 可选；默认 5，范围 1–5 |
| `--item-ids` | 可选；逗号分隔，指定要采集的商品（跳过列表前 N 条选择逻辑） |
| `--out-dir` | 可选；默认 `data` |
| `--batch-name` | 可选；默认 `ingest_<userId>_<时间戳>` |

采集规则：

- 列表：`get_user_items(userId, page_number=1, page_size=20, need_group_info=True)`，取默认分组的 `cardList` 前 N 条（不足 N 条时按实际数量）。
- 每条调 `get_item_info(itemId)`，提取 `title / desc / imageInfos / categoryId`，价格取 `soldPrice`（缺失时取 `minPrice`）。
- 图片：最多 9 张，下载到 `data/ingest/<itemId>/1.<ext>`（按 content-type 决定扩展名），单文件 ≤ 10 MB。
- 标题规范化：去零宽字符 → 压成单行 → 截断到 30 字符；发生截断/压行时写入 `manifest["items"][i]["warnings"]`。
- 类目校验：源商品 `categoryId` 必须等于模板商品的 `itemCatDTO.catId`；不一致的条目**跳过并记入 `manifest["skipped"]`**。
- 去重：同一 itemId 只采集一次。
- 输出：
  - `data/manifest_<batch>.json`（`publish_batch.py` 的输入），条目 `key = "src-<itemId>"`，额外字段 `sourceItemId`、`warnings`。
  - `data/ingest/<itemId>/` 图片文件。

### 4.2 发布清单（manifest，`publish_batch.py` 输入）

```json
{
  "templateItemId": "1100167609679",
  "items": [
    {
      "key": "src-1088280484044",
      "sourceItemId": "1088280484044",
      "title": "规范化后的标题（1–30 字符，单行）",
      "desc": "源商品描述",
      "priceYuan": "3.99",
      "quantity": 1,
      "images": ["C:/repo/data/ingest/1088280484044/1.webp"],
      "warnings": ["标题超长，已截断到 30 字符"]
    }
  ],
  "skipped": [{"sourceItemId": "...", "reason": "类目不一致"}]
}
```

发布侧校验（`validate_manifest`）：必填字段与 §4.2 一致；**允许额外字段**（`sourceItemId` / `warnings` / `skipped`）；`key` 唯一；标题/价格/图片规则见下表。

| 字段 | 规则 |
|---|---|
| `templateItemId` | 必填；自己商品 itemId |
| `items` | 必填；1–5 条 |
| `items[].key` | 必填；唯一；`[a-z0-9_-]{1,40}` |
| `items[].title` | 必填；1–30 字符；单行；首尾无空白 |
| `items[].desc` | 可空；≤ 2000 字符 |
| `items[].priceYuan` | 必填；两位小数；0.01–9999.99 |
| `items[].quantity` | 可选；默认 1；1–999 |
| `items[].images` | 必填；1–9 个存在的本地文件；jpg/jpeg/png/webp/gif；≤ 10 MB |
| 重复标题 | 整批任意两条标题相同 → 拒绝（重复铺货风险） |

## 5. 运行流程

**阶段 A：采集（只读 + 下载图片）**

1. 读取 Cookie（缺 → 退出码 3）；`get_token` 校验登录态（失败 → 退出码 4）。
2. 解析主页链接 → userId；`get_item_edit_detail(templateItemId)` 取模板并读取 `itemCatDTO.catId`。
3. 拉主页列表 → 选前 N 条 → 逐条取详情 → 下载图片 → 规范化标题 → 类目校验。
4. 生成 `manifest_<batch>.json` + `ingest/<itemId>/`，控制台打印每条的状态与 `skipped` 原因。

**阶段 B：发布（写操作）**

1. 读取 Cookie；加载并校验 manifest（不合法 → 3）。
2. 预检（只读）：`get_token` → `prepublish_check` 必须 `limited == false`（否则 4）→ `get_item_edit_detail(templateItemId)`。
3. 载入批次状态，过滤已完成条目。
4. 逐条：限速 → 上传图片 → 组 payload → dry-run 或发布 → 自检 → 失败回滚。
5. 写报告 `data/publish_report_<batch>_<ts>.json`。

## 6. 状态与断点语义

状态文件：`data/publish_state_<batch>.json`（`batch` 默认取 manifest 文件名去扩展名）。

| 状态 | 含义 | 重跑行为 |
|---|---|---|
| `pending` | 未处理 | 正常处理 |
| `publishing` | 已发出发布请求、未确认结果 | 视为 `unknown`，默认跳过并警告 |
| `published` | 发布并自检通过 | 跳过 |
| `rolled_back` | 已发布但自检失败并下架 | 跳过 |
| `failed` | 发布请求失败（未产生商品） | 跳过（人工判断） |
| `dry_run` | 只生成 payload | 跳过 |

状态写入必须「先写临时文件再原子替换」，且在发出 publish 请求**之前**落盘 `publishing`。

## 7. 错误分类与退出码（两个脚本一致）

| 退出码 | 含义 |
|---|---|
| 0 | 全部成功（采集清单生成 / 全部发布或 dry-run） |
| 2 | 未预期异常 |
| 3 | 配置/参数/manifest 错误（含缺 Cookie） |
| 4 | 预检失败（登录态失效 / `limited == true` / 模板不可用） |
| 5 | 部分条目失败或触发中止（仍有条目成功） |

令牌引导重试：任何请求返回 `ret` 含 `TOKEN_EMPTY` / `TOKEN_EXOIRED` / `TOKEN_EXPIRED` 时自动重发，最多 2 次、间隔 0.8s。

## 8. 风险与安全

- 真实写操作只发生在 `--confirm` 且预检通过之后；失败必须回滚下架。
- `--limit` 硬上限 5；采集与发布都是 1–5 条。
- Cookie 只从环境变量读取，不落盘、不进日志、不写仓库。
- 内容权利与合规责任由用户承担（用户已确认）。

## 9. 测试策略

- **离线单测**（不依赖第三方包，Python 3.8 可跑）：
  - 采集：主页链接解析、前 N 条选择、详情字段提取、标题规范化/截断警告、价格映射、类目不一致跳过、图片下载（注入假 fetch）、≤9 张上限、去重、生成的 manifest 能被发布侧校验通过。
  - 发布：manifest 校验、desc 合成、payload 构造、令牌重试、限速、状态机、单条编排（FakeApi）、CLI 分支。
- **集成测试**（真实 `XianyuApis` + 假 `post_json`，CI 执行；本机缺依赖时 skip）：采集侧验证 `get_item_info` 参数与响应字段提取；发布侧验证 `publish_item` 请求体。
- **真实执行**不作为自动测试：人工按 `docs/publish_batch_runbook.md` 走（采集 → dry-run → 1 条 → 3–5 条 → 异常回滚）。

## 10. 已知未决

- `titleDescSeparate=true` 未验证；发布侧采用已验证行为（描述首行 = 标题）。
- 采集取的是主页列表接口返回顺序的前 N 条，不保证是"最新上架"；如需指定商品可用 `--item-ids`。
- 标题截断会改变原始内容；截断事件会写入 manifest `warnings`，dry-run 可见。
- 平台无删除接口，`rolled_back` 条目会留在「已下架」，需人工删除。
- 发布后的非 `0` / `-2` itemStatus 含义未知；自检只拒绝 `-2`，其余记录在报告中人工复核。
