# 闲鱼小批量发布（3–5 条）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpower-subagent-driven-development (recommended) or superpower-executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 新增两个 CLI：`scripts/link_to_manifest.py`（从一个人的闲鱼主页链接采集前 1–5 条商品，生成发布清单）与 `scripts/publish_batch.py`（把清单发布到自己店铺，带预检、限速、逐条自检、失败自动下架回滚、断点续跑与报告）。

**Architecture:** 两阶段：采集脚本负责「主页列表 → 逐条详情 → 下载图片 → 规范化标题 → 类目校验 → manifest」；发布脚本负责「manifest 校验 → 只读预检 → 逐条上传/发布/自检/回滚」，状态写 `data/publish_state_*.json`，payload 与报告留档在 `data/`。两者都不修改 `src/pyxianyu/**`，复用库现有接口与 `scripts/collect_user_items.py` 的 Cookie/环境变量工具。

**Tech Stack:** Python 3.9+（脚本保持 3.8 可运行）、标准库（argparse/json/dataclasses/csv-free）、复用 `pyxianyu` 的 `XianyuApis`、unittest。

**Spec:** `docs/superpowers/specs/2026-11-15-small-batch-publish-design.md`

## Global Constraints

- 只新增这些文件：`scripts/publish_batch.py`、`scripts/link_to_manifest.py`、`tests/test_publish_batch.py`、`tests/test_publish_batch_integration.py`、`tests/test_link_to_manifest.py`、`tests/test_link_to_manifest_integration.py`、`scripts/publish_manifest.example.json`、`docs/publish_batch_runbook.md`；保留既有 `scripts/collect_user_items.py`、`tests/test_collect_user_items*.py` 不变。**不修改 `src/pyxianyu/**`。**
- 采集只按用户提供的**一个人主页链接**取前 5 条（`--limit` 1–5），不翻页、不遍历全部分组；不加工描述与图片，仅做标题必要规范化（去零宽、压单行、超长截断并写 `warnings`）。内容权利与合规责任由用户承担（用户已确认）。
- Cookie 只从环境变量读取（`XIANYU_COOKIE` / `XIANYU_COOKIE_FILE`，复用 `collect_user_items.load_env/resolve_cookie`）；不得写入仓库、日志和报告。
- 默认 dry-run；真实发布必须显式 `--confirm`，且单批 `--limit` 默认 5、最大 5；连续失败 2 条中止整批。采集与发布单次都是 1–5 条。
- 发布间隔默认 `45.0` 秒 + `15.0` 秒随机抖动（`--interval` / `--jitter` 可调）。
- 任何 mtop 请求返回 `ret` 含 `TOKEN_EMPTY` / `TOKEN_EXOIRED` / `TOKEN_EXPIRED` 时自动重发，最多重试 2 次、间隔 0.8s。
- `titleDescSeparate` 必须保持 `"false"`，并保证 **`desc` 第一行 == `title`**（已实测的平台行为，不能用 `itemTextDTO.title` 控制标题）。
- 模板只能来自用户自己商品的 `get_item_edit_detail`；他人商品会被 `FAIL_BIZ_USER_NOT_AUTH` 拒绝。
- 自检规则：`get_item_info(itemId)` 的 `itemDO.title` 必须等于条目标题，且 `itemStatus` 不得为 `-2`；失败立即 `downshelf_item`。
- 输出全部落 `data/`（已 gitignore）：`publish_payloads_<batch>/`、`publish_state_<batch>.json`、`publish_report_<batch>_<ts>.json`。
- 本工作区不是 git 仓库：各任务的 commit 步骤仅在有 git 时执行，否则跳过并在记录中注明。
- 脚本运行环境：本机 `python` 为 3.8 且缺第三方依赖，离线单测用 `python` 跑、集成测试用 `py -3.13` 跑（缺依赖时自动 skip，CI 会全绿）。

## Review Focus

最可能让使用者踩坑、且必须由测试钉住的 5 类输入/失败模式：

1. **主页商品的标题超 30 字符 / 含零宽字符或换行** → 采集时必须规范化并写 `warnings`，否则清单校验会整批失败（Task 9）。
2. **源商品类目与模板类目不一致** → 采集必须跳过该条并记入 `skipped`，不得把错类目内容塞进模板（Task 9）。
3. **图片下载失败 / 超过 9 张 / 超过 10 MB** → 跳过该条或截断到 9 张并记录，不产生半成品清单（Task 9）。
4. **发布返回 SUCCESS 但标题被改写或商品变 `-2` 已下架** → 必须判失败并立即下架回滚（Task 5）。
5. **上一次运行在 publish 请求中途被杀** → 重跑时不得重复发布（Task 4）。

---

## File Structure

| 文件 | 责任 |
|---|---|
| `scripts/link_to_manifest.py`（新建） | 采集阶段：解析主页链接 → 取前 N 条 → 逐条详情 → 下载图片 → 规范化标题 → 类目校验 → 生成 manifest 与 `data/ingest/`。 |
| `scripts/publish_batch.py`（新建） | 发布阶段：manifest 校验、desc 合成、payload 构造、令牌重试、限速、状态机、单条编排、CLI。单文件，约 600 行，沿用 `scripts/collect_user_items.py` 风格。 |
| `tests/test_link_to_manifest.py`（新建） | 采集离线单测（`FakeIngestApi` + 假图片下载），`python`（3.8）可跑。 |
| `tests/test_link_to_manifest_integration.py`（新建） | 采集集成测试（真实 `XianyuApis` + 假 `post_json`）；缺依赖时 skip。 |
| `tests/test_publish_batch.py`（新建） | 发布离线单测（FakeApi 驱动），`python`（3.8）可跑，不依赖第三方包。 |
| `tests/test_publish_batch_integration.py`（新建） | 真实 `XianyuApis` + 假 `post_json`，验证 payload 经真实 `ItemApi.publish_item` 后的请求体；缺依赖时 skip。 |
| `scripts/publish_manifest.example.json`（新建） | 手写清单模板（含占位图片路径；实际清单也可由采集脚本生成）。 |
| `docs/publish_batch_runbook.md`（新建） | 全流程 runbook（采集 → dry-run → 1 条 → 3–5 条 → 异常回滚）。 |
| `docs/superpowers/specs/2026-11-15-small-batch-publish-design.md`（已存在） | 本计划的 spec。 |

---

### Task 1: manifest 加载与校验

**Files:**
- Create: `scripts/publish_batch.py`
- Create: `tests/test_publish_batch.py`

**Interfaces:**
- Consumes: 无（本任务建立模块骨架）
- Produces:
  - `class ManifestError(Exception)`
  - `MAX_ITEMS = 5`, `MAX_IMAGES = 9`, `MAX_IMAGE_BYTES = 10 * 1024 * 1024`, `TITLE_MAX_LEN = 30`, `DESC_MAX_LEN = 2000`, `PRICE_MIN_CENTS = 1`, `PRICE_MAX_CENTS = 999999`, `ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}`
  - `load_manifest(path: str) -> dict`
  - `validate_manifest(manifest: dict, *, base_dir: str = "", check_images: bool = True) -> list[str]`（返回错误消息列表，空列表表示通过）
  - `price_to_cents(value: Any) -> int`（`"3.99"` → `399`，非法抛 `ManifestError`）

- [ ] **Step 1: 写失败测试**

在 `tests/test_publish_batch.py` 顶部固定导入方式：

```python
import os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
import publish_batch as pb
```

测试与断言：

```python
def _entry(**kw):
    base = {"key": "a", "title": "示例标题", "desc": "正文", "priceYuan": "3.99",
            "quantity": 1, "images": ["cover.png"]}
    base.update(kw)
    return base

def _manifest(**kw):
    base = {"templateItemId": "1100167609679", "items": [_entry()]}
    base.update(kw)
    return base

class ManifestTest(unittest.TestCase):
    def test_valid_manifest_passes(self):
        self.assertEqual(pb.validate_manifest(_manifest(), check_images=False), [])

    def test_missing_template_item_id(self):
        manifest = _manifest(); manifest.pop("templateItemId")
        self.assertTrue(pb.validate_manifest(manifest, check_images=False))

    def test_duplicate_titles_rejected(self):
        manifest = _manifest(items=[_entry(key="a"), _entry(key="b")])
        errors = pb.validate_manifest(manifest, check_images=False)
        self.assertTrue(any("重复" in e for e in errors))

    def test_title_over_30_chars_rejected(self):
        errors = pb.validate_manifest(_manifest(items=[_entry(title="字" * 31)]), check_images=False)
        self.assertTrue(any("30" in e for e in errors))

    def test_title_with_newline_rejected(self):
        errors = pb.validate_manifest(_manifest(items=[_entry(title="第一行\n第二行")]), check_images=False)
        self.assertTrue(any("单行" in e for e in errors))

    def test_price_out_of_range_rejected(self):
        errors = pb.validate_manifest(_manifest(items=[_entry(priceYuan="0.00")]), check_images=False)
        self.assertTrue(errors)

    def test_more_than_5_items_rejected(self):
        items = [_entry(key=f"k{i}", title=f"标题{i}") for i in range(6)]
        self.assertTrue(pb.validate_manifest(_manifest(items=items), check_images=False))

    def test_missing_image_file_rejected(self):
        errors = pb.validate_manifest(_manifest(items=[_entry(images=["not-exists.png"])]),
                                      base_dir=ROOT, check_images=True)
        self.assertTrue(any("图片" in e for e in errors))

    def test_price_to_cents(self):
        self.assertEqual(pb.price_to_cents("3.99"), 399)
        with self.assertRaises(pb.ManifestError):
            pb.price_to_cents("3.9.9")

    def test_load_manifest_bad_json_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "m.json")
            open(path, "w", encoding="utf-8").write("{bad")
            with self.assertRaises(pb.ManifestError):
                pb.load_manifest(path)
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python tests\test_publish_batch.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'publish_batch'`

- [ ] **Step 3: 实现 `scripts/publish_batch.py` 的常量、`ManifestError`、`price_to_cents`、`load_manifest`、`validate_manifest`**

校验按 spec 第 4 节逐条实现；`check_images=False` 时跳过文件存在性/大小/扩展名检查（供 `--check-only --ignore-images` 用）。图片相对路径按 `base_dir` 解析。同时写模块 docstring（用法、退出码）。**本步不要写任何 CLI 或网络逻辑。**

- [ ] **Step 4: 运行测试确认通过**

Run: `python tests\test_publish_batch.py -v`
Expected: `Ran 10 tests ... OK`

- [ ] **Step 5: Commit**

```bash
git add scripts/publish_batch.py tests/test_publish_batch.py
git commit -m "feat(publish): add manifest loading and validation"
```

---

### Task 2: 描述合成与发布 payload 构造

**Files:**
- Modify: `scripts/publish_batch.py`
- Modify: `tests/test_publish_batch.py`

**Interfaces:**
- Consumes: Task 1 的常量与 `ManifestError`
- Produces:
  - `compose_desc(title: str, desc: str) -> str` — 保证 `result.splitlines()[0] == title`
  - `build_publish_payload(template: dict, entry: dict, uploaded_images: list[dict]) -> dict`
  - `TEMPLATE_DROP_KEYS = ("itemId", "uniqueCode", "redirectUrl", "jumpUrl", "itemTimestampDTO")`
  - `uploaded_images` 元素结构：`{"url": str, "width": "800", "height": "800", "major": True}`

- [ ] **Step 1: 写失败测试**

```python
class PayloadTest(unittest.TestCase):
    TEMPLATE = {"itemId": "1", "uniqueCode": "x", "redirectUrl": "r", "jumpUrl": "j",
                "itemTimestampDTO": {}, "itemCatDTO": {"catId": "50023914"},
                "properties": "15808291:60465429", "itemAddrDTO": {"prov": "黑龙江"},
                "itemPostFeeDTO": {"canFreeShipping": "true"}, "quantity": "1",
                "itemTypeStr": "b", "itemTextDTO": {"title": "旧标题", "desc": "旧描述"},
                "itemPriceDTO": {"priceInCent": "1"}, "imageInfoDOList": []}

    def test_compose_desc_prepends_title(self):
        self.assertEqual(pb.compose_desc("标题", "正文"), "标题\n\n正文")

    def test_compose_desc_no_duplicate(self):
        self.assertEqual(pb.compose_desc("标题", "标题\n\n正文"), "标题\n\n正文")

    def test_compose_desc_title_only(self):
        self.assertEqual(pb.compose_desc("标题", ""), "标题")

    def test_payload_drops_edit_only_keys(self):
        payload = pb.build_publish_payload(self.TEMPLATE, _entry(), [])
        for key in ("itemId", "uniqueCode", "redirectUrl", "jumpUrl", "itemTimestampDTO"):
            self.assertNotIn(key, payload)

    def test_payload_title_and_desc_first_line(self):
        payload = pb.build_publish_payload(self.TEMPLATE, _entry(title="我的标题", desc="正文"), [])
        self.assertEqual(payload["itemTextDTO"]["title"], "我的标题")
        self.assertEqual(payload["itemTextDTO"]["desc"].splitlines()[0], "我的标题")
        self.assertEqual(payload["itemTextDTO"]["titleDescSeparate"], "false")

    def test_payload_price_in_cent(self):
        payload = pb.build_publish_payload(self.TEMPLATE, _entry(priceYuan="12.30"), [])
        self.assertEqual(payload["itemPriceDTO"]["priceInCent"], "1230")
        self.assertEqual(payload["itemPriceDTO"]["origPriceInCent"], "0")

    def test_payload_images_major_flags(self):
        images = [{"url": "u1", "width": "800", "height": "600", "major": True},
                  {"url": "u2", "width": "800", "height": "600", "major": False}]
        payload = pb.build_publish_payload(self.TEMPLATE, _entry(), images)
        self.assertEqual([i["url"] for i in payload["imageInfoDOList"]], ["u1", "u2"])
        self.assertEqual([i["major"] for i in payload["imageInfoDOList"]], ["true", "false"])
        self.assertEqual(payload["imageInfoDOList"][0]["widthSize"], "800")

    def test_payload_keeps_category_address_and_fee(self):
        payload = pb.build_publish_payload(self.TEMPLATE, _entry(), [])
        self.assertEqual(payload["itemCatDTO"]["catId"], "50023914")
        self.assertEqual(payload["itemAddrDTO"]["prov"], "黑龙江")
        self.assertEqual(payload["itemPostFeeDTO"]["canFreeShipping"], "true")

    def test_payload_quantity_default_and_emoji(self):
        payload = pb.build_publish_payload(self.TEMPLATE, _entry(title="标题🔥", quantity=None), [])
        self.assertEqual(payload["quantity"], "1")
        self.assertIn("🔥", payload["itemTextDTO"]["title"])
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python tests\test_publish_batch.py -v`
Expected: FAIL — `AttributeError: module 'publish_batch' has no attribute 'compose_desc'`

- [ ] **Step 3: 实现 `compose_desc` 与 `build_publish_payload`**

`build_publish_payload`：`payload = dict(template)` → 删除 `TEMPLATE_DROP_KEYS` → 覆盖 `itemTextDTO`（`titleDescSeparate="false"`, `title`, `desc=compose_desc(...)`, `wlDescription=title+desc`, `richTextDesc` 用与探针一致的结构 `{"type": None, "children": [{"type": "Element", "children": [{"type": "Text", "text": desc, "properties": {}}], "properties": {}}], "properties": {}, "version": "1.0"}`，序列化 `json.dumps(..., ensure_ascii=False)`）→ 覆盖 `imageInfoDOList`（`major` 转 `"true"/"false"`）→ 覆盖 `itemPriceDTO`（`priceInCent`、`origPriceInCent="0"`，保留模板其余键）→ `quantity`（缺省 `"1"`，转字符串）。

- [ ] **Step 4: 运行测试确认通过**

Run: `python tests\test_publish_batch.py -v`
Expected: `Ran 18 tests ... OK`

- [ ] **Step 5: Commit**

```bash
git add scripts/publish_batch.py tests/test_publish_batch.py
git commit -m "feat(publish): build publish payload from template"
```

---

### Task 3: 令牌引导重试与限速器

**Files:**
- Modify: `scripts/publish_batch.py`
- Modify: `tests/test_publish_batch.py`

**Interfaces:**
- Consumes: 无
- Produces:
  - `TOKEN_RETRY_MARKERS = ("TOKEN_EMPTY", "TOKEN_EXOIRED", "TOKEN_EXPIRED")`
  - `call_with_token_retry(fn, *, retries: int = 2, sleep=time.sleep, delay: float = 0.8)`
  - `class RateLimiter: __init__(self, interval: float, jitter: float, *, sleep=time.sleep, rand=random.uniform); wait(self) -> None`

- [ ] **Step 1: 写失败测试**

```python
class _ApiError(Exception):
    def __init__(self, ret):
        super().__init__(ret)
        self.ret = [ret]

class TokenRetryTest(unittest.TestCase):
    def test_retries_on_token_empty_then_succeeds(self):
        calls = {"n": 0}
        def fn():
            calls["n"] += 1
            if calls["n"] == 1:
                raise _ApiError("FAIL_SYS_TOKEN_EMPTY::令牌为空")
            return "ok"
        self.assertEqual(pb.call_with_token_retry(fn, sleep=lambda s: None), "ok")
        self.assertEqual(calls["n"], 2)

    def test_retries_on_token_expired(self):
        calls = {"n": 0}
        def fn():
            calls["n"] += 1
            if calls["n"] == 1:
                raise _ApiError("FAIL_SYS_TOKEN_EXOIRED::令牌过期")
            return "ok"
        self.assertEqual(pb.call_with_token_retry(fn, sleep=lambda s: None), "ok")

    def test_no_retry_on_other_errors(self):
        calls = {"n": 0}
        def fn():
            calls["n"] += 1
            raise _ApiError("FAIL_BIZ_FORBIDDEN::超限")
        with self.assertRaises(_ApiError):
            pb.call_with_token_retry(fn, sleep=lambda s: None)
        self.assertEqual(calls["n"], 1)

    def test_raises_after_retries_exhausted(self):
        calls = {"n": 0}
        def fn():
            calls["n"] += 1
            raise _ApiError("FAIL_SYS_TOKEN_EMPTY::令牌为空")
        with self.assertRaises(_ApiError):
            pb.call_with_token_retry(fn, retries=2, sleep=lambda s: None)
        self.assertEqual(calls["n"], 3)

    def test_limiter_sleeps_interval_plus_jitter(self):
        sleeps = []
        limiter = pb.RateLimiter(45.0, 15.0, sleep=sleeps.append, rand=lambda a, b: 5.0)
        limiter.wait(); limiter.wait(); limiter.wait()
        self.assertEqual(sleeps, [50.0, 50.0])

    def test_limiter_no_sleep_on_first_call(self):
        sleeps = []
        pb.RateLimiter(45.0, 15.0, sleep=sleeps.append, rand=lambda a, b: 0.0).wait()
        self.assertEqual(sleeps, [])
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python tests\test_publish_batch.py -v`
Expected: FAIL — `AttributeError ... call_with_token_retry`

- [ ] **Step 3: 实现重试与限速**

`call_with_token_retry`：非令牌错误立即抛出；令牌错误且 `attempt < retries` 时 `sleep(delay)` 后重试；耗尽后抛最后一次异常。`RateLimiter`：第一次 `wait()` 不睡，之后每次 `sleep(interval + rand(0, jitter))`。

- [ ] **Step 4: 运行测试确认通过**

Run: `python tests\test_publish_batch.py -v`
Expected: `Ran 24 tests ... OK`

- [ ] **Step 5: Commit**

```bash
git add scripts/publish_batch.py tests/test_publish_batch.py
git commit -m "feat(publish): add token bootstrap retry and rate limiter"
```

---

### Task 4: 批次状态（断点续跑）

**Files:**
- Modify: `scripts/publish_batch.py`
- Modify: `tests/test_publish_batch.py`

**Interfaces:**
- Consumes: 无
- Produces:
  - `STATUS_PENDING/PUBLISHING/PUBLISHED/ROLLED_BACK/FAILED/DRY_RUN/UNKNOWN` 字符串常量
  - `SKIPPABLE_STATUSES = ("published", "rolled_back", "dry_run", "failed", "unknown")`
  - `class BatchState: __init__(path: str, entries: dict); classmethod load(path) -> BatchState; save() -> None; status_of(key: str) -> str; mark(key: str, status: str, **fields) -> None; skippable(key: str) -> bool; items() -> list[dict]`

- [ ] **Step 1: 写失败测试**

```python
class BatchStateTest(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            state = pb.BatchState.load(path)
            state.mark("a", pb.STATUS_PUBLISHED, itemId="123")
            state.save()
            again = pb.BatchState.load(path)
            self.assertEqual(again.status_of("a"), "published")
            self.assertEqual(again.entries["a"]["itemId"], "123")

    def test_publishing_becomes_unknown_on_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            json.dump({"entries": {"a": {"status": "publishing"}}}, open(path, "w", encoding="utf-8"))
            state = pb.BatchState.load(path)
            self.assertEqual(state.status_of("a"), "unknown")
            self.assertTrue(state.skippable("a"))

    def test_skippable_after_publish(self):
        state = pb.BatchState("noop.json", {})
        state.mark("a", pb.STATUS_PUBLISHED)
        self.assertTrue(state.skippable("a"))
        self.assertFalse(state.skippable("b"))

    def test_save_is_atomic(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            state = pb.BatchState.load(path)
            state.mark("a", pb.STATUS_DRY_RUN)
            state.save()
            self.assertEqual(os.listdir(tmp), ["state.json"])

    def test_mark_records_extra_fields_and_timestamp(self):
        state = pb.BatchState("noop.json", {})
        state.mark("a", pb.STATUS_FAILED, error="boom")
        self.assertEqual(state.entries["a"]["error"], "boom")
        self.assertIn("updatedAt", state.entries["a"])
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python tests\test_publish_batch.py -v`
Expected: FAIL — `AttributeError ... BatchState`

- [ ] **Step 3: 实现 `BatchState`**

`load`：文件不存在返回空状态；存在则解析，并把 `publishing` 就地改为 `unknown`（内存中改写，不自动保存）。`save`：写 `path + ".tmp"` 后 `os.replace`；父目录不存在则创建。`mark`：写入 `status`、`updatedAt`（ISO8601）、以及额外字段。

- [ ] **Step 4: 运行测试确认通过**

Run: `python tests\test_publish_batch.py -v`
Expected: `Ran 29 tests ... OK`

- [ ] **Step 5: Commit**

```bash
git add scripts/publish_batch.py tests/test_publish_batch.py
git commit -m "feat(publish): add resumable batch state"
```

---

### Task 5: 单条发布编排（上传 → 发布 → 自检 → 回滚）

**Files:**
- Modify: `scripts/publish_batch.py`
- Modify: `tests/test_publish_batch.py`

**Interfaces:**
- Consumes: Task 1–4 的 `load_manifest` 之外全部产出
- Produces:
  - `upload_entry_images(api, entry, *, call=call_with_token_retry) -> list[dict]` —— 每条 `api.upload_media(path)` 返回 `{"object": {"url", "pix"}}`，转成 `{"url", "width", "height", "major"}`
  - `verify_published(api, item_id, expected_title, *, call=call_with_token_retry) -> tuple[bool, str]`
  - `rollback_published(api, item_id, *, call=call_with_token_retry) -> dict`
  - `publish_one(api, template: dict, entry: dict, state: BatchState, *, dry_run: bool, payload_dir: str, limiter=None, log=print, call=call_with_token_retry) -> dict` —— 返回 `{"key","status","itemId","error","payloadPath"}`
  - 测试辅助 `class FakeApi`（定义在 `tests/test_publish_batch.py`，供后续任务复用）

- [ ] **Step 1: 写失败测试**

```python
class FakeApi:
    def __init__(self, upload_exc=None, publish_exc=None, publish_item_id="999",
                 detail_title="示例标题", detail_status="0"):
        self.calls = []
        self.upload_exc = upload_exc
        self.publish_exc = publish_exc
        self.publish_item_id = publish_item_id
        self.detail_title = detail_title
        self.detail_status = detail_status

    def upload_media(self, path):
        self.calls.append(("upload", path))
        if self.upload_exc:
            raise self.upload_exc
        return {"object": {"url": f"https://img.example/{os.path.basename(path)}", "pix": "800x600"}}

    def publish_item(self, payload):
        self.calls.append(("publish", payload))
        if self.publish_exc:
            raise self.publish_exc
        return {"ret": ["SUCCESS::调用成功"], "data": {"itemId": self.publish_item_id}}

    def get_item_info(self, item_id):
        self.calls.append(("verify", item_id))
        return {"ret": ["SUCCESS::调用成功"],
                "data": {"itemDO": {"title": self.detail_title, "itemStatus": self.detail_status}}}

    def downshelf_item(self, item_id):
        self.calls.append(("downshelf", item_id))
        return {"ret": ["SUCCESS::调用成功"]}


class PublishOneTest(unittest.TestCase):
    def _run(self, api, state=None, dry_run=False):
        with tempfile.TemporaryDirectory() as tmp:
            state = state or pb.BatchState("noop.json", {})
            return pb.publish_one(api, PayloadTest.TEMPLATE, _entry(key="a", title="示例标题"),
                                  state, dry_run=dry_run, payload_dir=tmp,
                                  log=lambda m: None, call=lambda fn: fn())

    def test_success_path(self):
        api = FakeApi()
        result = self._run(api)
        self.assertEqual(result["status"], "published")
        self.assertEqual(result["itemId"], "999")
        self.assertEqual([c[0] for c in api.calls], ["upload", "publish", "verify"])

    def test_upload_failure_skips_publish(self):
        api = FakeApi(upload_exc=RuntimeError("upload boom"))
        result = self._run(api)
        self.assertEqual(result["status"], "failed")
        self.assertNotIn("publish", [c[0] for c in api.calls])

    def test_publish_exception_marks_failed_without_rollback(self):
        api = FakeApi(publish_exc=RuntimeError("publish boom"))
        result = self._run(api)
        self.assertEqual(result["status"], "failed")
        self.assertNotIn("downshelf", [c[0] for c in api.calls])

    def test_title_mismatch_rolls_back(self):
        api = FakeApi(detail_title="被平台改写的标题")
        result = self._run(api)
        self.assertEqual(result["status"], "rolled_back")
        self.assertIn("downshelf", [c[0] for c in api.calls])

    def test_status_down_rolls_back(self):
        api = FakeApi(detail_status="-2")
        result = self._run(api)
        self.assertEqual(result["status"], "rolled_back")

    def test_dry_run_makes_no_write_calls(self):
        api = FakeApi()
        with tempfile.TemporaryDirectory() as tmp:
            state = pb.BatchState("noop.json", {})
            result = pb.publish_one(api, PayloadTest.TEMPLATE, _entry(key="a"),
                                    state, dry_run=True, payload_dir=tmp, log=lambda m: None)
            self.assertEqual(result["status"], "dry_run")
            self.assertEqual(api.calls, [])
            self.assertTrue(os.path.exists(result["payloadPath"]))
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python tests\test_publish_batch.py -v`
Expected: FAIL — `AttributeError ... publish_one`

- [ ] **Step 3: 实现上传/自检/回滚/单条编排**

要求：
- `upload_entry_images`：取 `resp["object"]`，`pix` 形如 `"800x600"` 拆宽高；第一张 `major=True`，其余 `False`。
- `publish_one`：`limiter.wait()`（若给了 limiter）→ 上传（异常则 `state.mark(key, FAILED, error=...)` 并返回 failed）→ 组 payload 并**始终**写入 `payload_dir/<key>.json` → dry-run 时把 `imageInfoDOList[].url` 替换为 `"__DRY_RUN__:<本地路径>"` 后落盘并返回 dry_run → 否则 `state.mark(key, PUBLISHING, payloadPath=...)` + `state.save()` → `call(lambda: api.publish_item(payload))` → 取 `data.itemId`（缺失判 failed）→ `verify_published` → 失败则 `rollback_published` 并标 `ROLLED_BACK`；成功标 `PUBLISHED`。
- `verify_published`：`get_item_info` 异常返回 `(False, "verify error: ...")`；`itemDO.title == expected_title` 且 `str(itemDO.itemStatus) != "-2"` 才算通过。
- 任何 `state.mark` 后都调用 `state.save()`（`path == "noop.json"` 时 save 也照常写，测试用临时目录忽略）。

- [ ] **Step 4: 运行测试确认通过**

Run: `python tests\test_publish_batch.py -v`
Expected: `Ran 35 tests ... OK`

- [ ] **Step 5: Commit**

```bash
git add scripts/publish_batch.py tests/test_publish_batch.py
git commit -m "feat(publish): publish one item with verify and rollback"
```

---

### Task 6: CLI 主流程（预检、批处理、中止、报告、退出码）

**Files:**
- Modify: `scripts/publish_batch.py`
- Modify: `tests/test_publish_batch.py`

**Interfaces:**
- Consumes: `collect_user_items` 的 `load_env` / `resolve_cookie` / `ensure_bootstrap_token` / `CookieError`；Task 1–5 全部产出
- Produces:
  - `class PreflightError(Exception)`
  - `preflight(api, template_item_id: str, *, call=call_with_token_retry) -> dict`（返回模板 data）
  - `run_batch(api, manifest: dict, *, limit: int, dry_run: bool, payload_dir: str, state: BatchState, limiter, log=print, call=call_with_token_retry) -> list[dict]`
  - `build_report(manifest: dict, results: list[dict]) -> dict`
  - `_load_pyxianyu()`（延迟导入，返回 `(trans_cookies, generate_device_id, XianyuApis)` 三元组，与 `collect_user_items._load_pyxianyu` 一致）
  - `build_parser() -> argparse.ArgumentParser`；`main(argv: Optional[list] = None) -> int`
  - CLI：`--manifest`(必填) `--confirm` `--limit`(默认5,最大5) `--interval`(45) `--jitter`(15) `--out-dir`(data) `--state` `--template-item-id` `--batch-name` `--check-only` `--ignore-images`

- [ ] **Step 1: 写失败测试**

```python
class CliTest(unittest.TestCase):
    def test_check_only_without_cookie_returns_0(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "m.json")
            json.dump(_manifest(), open(path, "w", encoding="utf-8"))
            self.assertEqual(pb.main(["--manifest", path, "--check-only", "--ignore-images"]), 0)

    def test_check_only_never_loads_pyxianyu(self):
        with patch.object(pb, "_load_pyxianyu", side_effect=AssertionError("must not load")):
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "m.json")
                json.dump(_manifest(), open(path, "w", encoding="utf-8"))
                self.assertEqual(pb.main(["--manifest", path, "--check-only", "--ignore-images"]), 0)

    def test_report_does_not_contain_cookie(self):
        report = pb.build_report(_manifest(), [{"key": "a", "status": "dry_run",
                                                "itemId": None, "error": "",
                                                "payloadPath": "p"}])
        dumped = json.dumps(report, ensure_ascii=False).lower()
        self.assertNotIn("cookie", dumped)
        self.assertNotIn("_m_h5_tk", dumped)

    def test_missing_cookie_returns_3(self):
        with patch.dict(os.environ, {"XIANYU_COOKIE": "", "XIANYU_COOKIE_FILE": "", "XY_COOKIE_STR": ""}):
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "m.json")
                json.dump(_manifest(), open(path, "w", encoding="utf-8"))
                self.assertEqual(pb.main(["--manifest", path]), 3)

    def test_preflight_limited_returns_4(self):
        api = FakeApi()
        api.prepublish_check = lambda: {"data": {"limited": True}}
        api.get_token = lambda: {"data": {"accessToken": "t"}}
        api.get_item_edit_detail = lambda item_id: {"data": dict(PayloadTest.TEMPLATE)}
        loader = lambda: (lambda s: {}, lambda uid: "dev", lambda cookies, device_id: api)
        with patch.object(pb, "_load_pyxianyu", loader), \
             patch.object(pb, "resolve_cookie", lambda env, root: "unb=1; _m_h5_tk=t"), \
             patch.object(pb, "ensure_bootstrap_token", lambda s: (s, False)):
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "m.json")
                json.dump(_manifest(), open(path, "w", encoding="utf-8"))
                self.assertEqual(pb.main(["--manifest", path, "--confirm", "--out-dir", tmp]), 4)

    def test_without_confirm_is_dry_run(self):
        api = self._fake_api()
        with self._main_patches(api):
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "m.json")
                json.dump(_manifest(), open(path, "w", encoding="utf-8"))
                code = pb.main(["--manifest", path, "--out-dir", tmp,
                                "--state", os.path.join(tmp, "s.json")])
                self.assertEqual(code, 0)
                kinds = [c[0] for c in api.calls]
                self.assertNotIn("publish", kinds)
                self.assertNotIn("upload", kinds)

    def test_limit_cap_rejects_over_5(self):
        parser = pb.build_parser()
        self.assertEqual(parser.parse_args(["--manifest", "m.json", "--limit", "5"]).limit, 5)
        with self.assertRaises(SystemExit):
            parser.parse_args(["--manifest", "m.json", "--limit", "6"])

    def test_consecutive_failures_abort(self):
        manifest = _manifest(items=[_entry(key=f"k{i}", title=f"标题{i}") for i in range(3)])
        state = pb.BatchState("noop.json", {})

        def fake_publish_one(api, template, entry, state, **kwargs):
            return {"key": entry["key"], "status": "failed", "itemId": None,
                    "error": "boom", "payloadPath": ""}

        with patch.object(pb, "publish_one", fake_publish_one):
            results = pb.run_batch(None, manifest, limit=5, dry_run=False,
                                   payload_dir=".", state=state, limiter=None,
                                   log=lambda m: None)
        self.assertEqual(len(results), 2)  # 连续 2 条失败即中止

    def test_report_written(self):
        api = self._fake_api()
        with self._main_patches(api):
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "m.json")
                json.dump(_manifest(), open(path, "w", encoding="utf-8"))
                code = pb.main(["--manifest", path, "--out-dir", tmp,
                                "--state", os.path.join(tmp, "s.json"), "--batch-name", "t"])
                self.assertEqual(code, 0)
                reports = [f for f in os.listdir(tmp) if f.startswith("publish_report_t_")]
                self.assertEqual(len(reports), 1)
                with open(os.path.join(tmp, reports[0]), encoding="utf-8") as fh:
                    payload = json.load(fh)
                self.assertEqual(payload["summary"]["dryRun"], 1)
                self.assertEqual(payload["summary"]["published"], 0)

    # 以下两个 helper 供上面用例复用
    def _fake_api(self):
        api = FakeApi()
        api.get_token = lambda: {"data": {"accessToken": "t"}}
        api.prepublish_check = lambda: {"data": {"limited": False}}
        api.get_item_edit_detail = lambda item_id: {"data": dict(PayloadTest.TEMPLATE)}
        return api

    def _main_patches(self, api):
        from contextlib import ExitStack
        stack = ExitStack()
        loader = lambda: (lambda s: {}, lambda uid: "dev", lambda cookies, device_id: api)
        stack.enter_context(patch.object(pb, "_load_pyxianyu", loader))
        stack.enter_context(patch.object(pb, "resolve_cookie",
                                         lambda env, root: "unb=1; _m_h5_tk=t"))
        stack.enter_context(patch.object(pb, "ensure_bootstrap_token", lambda s: (s, False)))
        return stack

    def test_report_counts_statuses(self):
        results = [
            {"key": "a", "status": "published", "itemId": "1"},
            {"key": "b", "status": "rolled_back", "itemId": "2"},
            {"key": "c", "status": "failed", "itemId": None},
        ]
        summary = pb.build_report(_manifest(), results)["summary"]
        self.assertEqual(summary["published"], 1)
        self.assertEqual(summary["rolledBack"], 1)
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(summary["total"], 3)
```

（`FakeApi` 来自 Task 5；`build_report` 的 summary 键为 `total/published/rolledBack/failed/dryRun`。）

- [ ] **Step 2: 运行测试确认失败**

Run: `python tests\test_publish_batch.py -v`
Expected: FAIL — `AttributeError ... main`

- [ ] **Step 3: 实现预检、批处理循环、报告、CLI**

要求：
- `preflight`：`get_token` → `prepublish_check`（`data.limited` 为真/`"true"` 抛 `PreflightError`）→ `get_item_edit_detail(template_item_id)` 返回 `data`。
- `run_batch`：遍历未 `skippable` 的条目，最多 `limit` 条；逐条 `publish_one`；连续 2 条 `failed`/`rolled_back` 立即中止并记 `{"aborted": True, "reason": "consecutive_failures"}`；限速器只在真实发布、且非第一条真实条目时使用（dry-run 不限速）。
- `main`：`--check-only` → 只校验（`--ignore-images` 传给 `check_images=False`），通过返回 0、失败返回 3；否则解析 Cookie（`CookieError` → 3）→ `ensure_bootstrap_token` → `_load_pyxianyu()` 构建 `XianyuApis` → `preflight`（`PreflightError` → 4）→ `BatchState.load` → `run_batch` → 写报告 → 退出码 0/5。
- 报告结构：`{"batch": str, "confirmed": bool, "startedAt": str, "finishedAt": str, "summary": {"total","published","rolledBack","failed","dryRun"}, "items": [...]}`。

- [ ] **Step 4: 运行测试确认通过**

Run: `python tests\test_publish_batch.py -v`
Expected: `Ran 45 tests ... OK`

- [ ] **Step 5: Commit**

```bash
git add scripts/publish_batch.py tests/test_publish_batch.py
git commit -m "feat(publish): add batch CLI with preflight and report"
```

---

### Task 7: 集成测试（真实 ItemApi + 假 post_json）

**Files:**
- Create: `tests/test_publish_batch_integration.py`

**Interfaces:**
- Consumes: `publish_batch.build_publish_payload`；真实 `pyxianyu.xianyu_apis.XianyuApis`
- Produces: 无（测试文件）

- [ ] **Step 1: 写测试文件（含导入路径与内联模板）**

文件顶部：

```python
import json, os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
import publish_batch

try:
    from pyxianyu.xianyu_apis import XianyuApis
    _HAS = True
except Exception:
    _HAS = False

TEMPLATE = {"itemId": "1", "itemCatDTO": {"catId": "50023914"},
            "itemTextDTO": {"title": "旧", "desc": "旧"},
            "itemPriceDTO": {"priceInCent": "1"}, "imageInfoDOList": [],
            "itemAddrDTO": {"prov": "黑龙江"}, "quantity": "1", "itemTypeStr": "b"}
ENTRY = {"key": "a", "title": "标题", "desc": "正文", "priceYuan": "3.99",
         "quantity": 1, "images": ["a.png"]}
IMAGES = [{"url": "https://img.example/a.png", "width": "800", "height": "600", "major": True}]

@unittest.skipUnless(_HAS, "pyxianyu 依赖未安装")
class PublishPayloadIntegrationTest(unittest.TestCase):
    def test_payload_passes_through_real_publish_item(self):
        api = XianyuApis({"unb": "1", "_m_h5_tk": "tk_1700000000000"}, "dev-id")
        captured = {}

        class _Resp:
            status_code = 200
            url = "u"
            cookies = {}
            def json(self):
                return {"ret": ["SUCCESS::调用成功"], "data": {"itemId": "999"}}
            def raise_for_status(self):
                pass

        def fake_post(url, params, data_val, headers=None, verify=None):
            captured["params"] = dict(params)
            captured["data"] = json.loads(data_val)
            return _Resp()

        api.client.post_json = fake_post
        payload = publish_batch.build_publish_payload(TEMPLATE, ENTRY, IMAGES)
        out = api.publish_item(payload)

        self.assertIn("SUCCESS", out["ret"][0])
        sent = captured["data"]
        self.assertEqual(sent["bizcode"], "pcMainPublish")
        self.assertEqual(sent["publishScene"], "pcMainPublish")
        self.assertEqual(sent["sourceId"], "publish")
        self.assertEqual(len(sent["uniqueCode"]), 32)
        self.assertEqual(sent["itemTextDTO"]["title"], "标题")
        self.assertEqual(sent["itemTextDTO"]["desc"].splitlines()[0], "标题")
        self.assertEqual(sent["itemPriceDTO"]["priceInCent"], "399")
        self.assertEqual(sent["itemCatDTO"]["catId"], "50023914")
```

- [ ] **Step 2: 本机运行（预期 skip）**

Run: `py -3.13 tests\test_publish_batch_integration.py -v`
Expected: `Ran 1 test ... OK (skipped=1)` —— 本机缺 `blackboxprotobuf` / `loguru`，集成测试按设计跳过；断言本身与 Task 2 单测同源，跳过不代表未覆盖。

- [ ] **Step 3: 在有完整依赖的环境运行（CI 或 `pip install -r requirements.txt` 后）**

Run: `py -3.13 tests\test_publish_batch_integration.py -v`
Expected: `Ran 1 test ... OK`（真实 `ItemApi.publish_item` 补齐 `bizcode/publishScene/sourceId/uniqueCode` 后，payload 断言全部通过）

- [ ] **Step 4: Commit**

```bash
git add tests/test_publish_batch_integration.py
git commit -m "test(publish): verify payload against real ItemApi"
```

---

### Task 8: 示例 manifest 与人工发布 runbook

**Files:**
- Create: `scripts/publish_manifest.example.json`
- Create: `docs/publish_batch_runbook.md`

**Interfaces:**
- Consumes: `publish_batch.py --check-only --ignore-images`
- Produces: 无（文档与模板）

- [ ] **Step 1: 写示例 manifest**

内容为 spec 第 4 节的骨架，`images` 使用占位路径（如 `C:/path/to/cover-1.png`），`key`/`title` 明确标注"替换成你自己的内容"。必须能被 `--check-only --ignore-images` 判为结构合法（此时只跳过图片存在性检查）。

- [ ] **Step 2: 运行校验**

Run: `python scripts\publish_batch.py --check-only --ignore-images --manifest scripts\publish_manifest.example.json`
Expected: 退出码 0，输出条目数摘要（若无 `--check-only` 实现则本步暴露缺口，回到 Task 6）。

- [ ] **Step 3: 写 runbook**

`docs/publish_batch_runbook.md` 至少包含：
1. 一次性准备：安装依赖（`pip install -r requirements.txt && pip install -e .`）、设置 `XIANYU_COOKIE`（推荐写 `.env.local`，已 gitignore）。
2. dry-run：`python scripts\publish_batch.py --manifest scripts\publish_manifest.example.json --out-dir data`，检查 `data/publish_payloads_<batch>/` 下每个 JSON。
3. 发 1 条：`--confirm --limit 1`；到店铺前台核对标题/价格/图片，确认标题等于清单标题（不是描述首行）。
4. 发 3–5 条：`--confirm --limit 5`，保持默认 45s±15s 间隔；观察是否出现限流/验证码/失败。
5. 异常处理：报告里 `rolledBack` 的条目已自动下架，需人工到店铺「已下架」删除；`failed` 条目可直接重跑（状态会跳过已成功条目）。
6. 收尾：退出登录使 Cookie 失效；不要在仓库提交 Cookie/状态文件。

- [ ] **Step 4: 验证文档可执行**

Run: `python scripts\publish_batch.py --check-only --ignore-images --manifest scripts\publish_manifest.example.json`（再次确认退出码 0），并人工通读 runbook 每条命令是否可直接复制执行。

- [ ] **Step 5: Commit**

```bash
git add scripts/publish_manifest.example.json docs/publish_batch_runbook.md
git commit -m "docs(publish): add manifest example and live runbook"
```

---

### Task 9: 主页采集 → 发布清单（`scripts/link_to_manifest.py`）

**Files:**
- Create: `scripts/link_to_manifest.py`
- Create: `tests/test_link_to_manifest.py`

**Interfaces:**
- Consumes: `publish_batch` 的 `MAX_ITEMS` / `MAX_IMAGES` / `MAX_IMAGE_BYTES` / `TITLE_MAX_LEN` / `price_to_cents` / `validate_manifest` / `call_with_token_retry` / `_load_pyxianyu`；`collect_user_items` 的 `parse_user_id` / `load_env` / `resolve_cookie` / `ensure_bootstrap_token` / `CookieError`
- Produces（供 Task 10/11 使用）:
  - `normalize_title(title: str) -> tuple[str, list[str]]` —— 返回（规范化标题，警告列表）
  - `extract_item_content(detail_data: dict) -> dict` —— 返回 `{"sourceItemId", "title", "desc", "images": [{"url", "width", "height"}], "categoryId", "priceYuan"}`
  - `fetch_bytes(url: str, *, timeout: int = 20) -> bytes`
  - `download_images(images: list[dict], dest_dir: str, *, fetch_image=fetch_bytes, max_images: int = MAX_IMAGES) -> list[str]` —— 返回保存后的本地路径列表
  - `collect_manifest(api, *, user_id: str, template_item_id: str, limit: int = 5, out_dir: str, batch_name: str, item_ids: Optional[list] = None, fetch_image=fetch_bytes, call=call_with_token_retry, log=print) -> dict`
  - `write_manifest(path: str, manifest: dict) -> str`
  - `build_parser() -> argparse.ArgumentParser`；`main(argv: Optional[list] = None) -> int`
  - CLI：`--profile-url` / `--user-id`（二选一必填）、`--template-item-id`（必填）、`--limit`（1–5，默认 5）、`--item-ids`（逗号分隔）、`--out-dir`（默认 data）、`--batch-name`

- [ ] **Step 1: 写失败测试**

```python
class FakeIngestApi:
    def __init__(self, cards, details, template=None):
        self.cards = cards
        self.details = details
        self.template = template or {"itemCatDTO": {"catId": "50023914"}}
        self.calls = []

    def get_token(self):
        self.calls.append(("token",))
        return {"data": {"accessToken": "t"}}

    def get_user_items(self, user_id, **kwargs):
        self.calls.append(("list", user_id))
        return {"data": {"cardList": self.cards}}

    def get_item_info(self, item_id):
        self.calls.append(("detail", item_id))
        result = self.details[item_id]
        if isinstance(result, Exception):
            raise result
        return result

    def get_item_edit_detail(self, item_id):
        self.calls.append(("template", item_id))
        return {"data": self.template}


def _card(item_id):
    return {"cardData": {"id": item_id, "detailParams": {"itemId": item_id}}}

def _detail(item_id, title="示例标题", desc="示例描述", cat="50023914", sold="3.99",
            images=None):
    image_infos = images if images is not None else [
        {"url": "https://img.example/{0}.jpg".format(item_id), "width": 800, "height": 600}]
    return {"ret": ["SUCCESS::调用成功"],
            "data": {"itemDO": {"itemId": item_id, "title": title, "desc": desc,
                                "categoryId": cat, "soldPrice": sold,
                                "imageInfos": image_infos}}}

class TitleNormalizeTest(unittest.TestCase):
    def test_truncates_to_30_with_warning(self):
        title, warnings = l2m.normalize_title("字" * 31)
        self.assertEqual(title, "字" * 30)
        self.assertTrue(warnings)

    def test_strips_zero_width_and_newlines(self):
        title, warnings = l2m.normalize_title(
            "\u200b标题\n第二行")
        self.assertEqual(title, "标题 第二行")
        self.assertTrue(warnings)

class IngestTest(unittest.TestCase):
    def _api(self):
        cards = [_card(str(i)) for i in range(10)]
        details = {str(i): _detail(str(i), title="标题{0}".format(i)) for i in range(10)}
        return FakeIngestApi(cards, details)

    def test_takes_first_limit_items(self):
        api = self._api()
        with tempfile.TemporaryDirectory() as tmp:
            manifest = l2m.collect_manifest(api, user_id="u1", template_item_id="t1",
                                            limit=2, out_dir=tmp, batch_name="b",
                                            fetch_image=lambda url: b"img")
            self.assertEqual(len(manifest["items"]), 2)
            self.assertEqual([c for c in api.calls if c[0] == "detail"],
                             [("detail", "0"), ("detail", "1")])

    def test_item_ids_override(self):
        api = self._api()
        with tempfile.TemporaryDirectory() as tmp:
            manifest = l2m.collect_manifest(api, user_id="u1", template_item_id="t1",
                                            limit=5, out_dir=tmp, batch_name="b",
                                            item_ids=["3", "5"], fetch_image=lambda url: b"img")
            self.assertEqual([i["sourceItemId"] for i in manifest["items"]], ["3", "5"])

    def test_skips_category_mismatch(self):
        api = self._api()
        api.details["0"] = _detail("0", cat="999")
        with tempfile.TemporaryDirectory() as tmp:
            manifest = l2m.collect_manifest(api, user_id="u1", template_item_id="t1",
                                            limit=1, out_dir=tmp, batch_name="b",
                                            fetch_image=lambda url: b"img")
            self.assertEqual(manifest["items"], [])
            self.assertEqual(len(manifest["skipped"]), 1)
            self.assertIn("类目", manifest["skipped"][0]["reason"])

    def test_dedupes_same_item_id(self):
        api = FakeIngestApi([_card("1"), _card("1")], {"1": _detail("1")})
        with tempfile.TemporaryDirectory() as tmp:
            manifest = l2m.collect_manifest(api, user_id="u1", template_item_id="t1",
                                            limit=5, out_dir=tmp, batch_name="b",
                                            fetch_image=lambda url: b"img")
            self.assertEqual(len(manifest["items"]), 1)

    def test_limits_images_to_nine(self):
        images = [{"url": "https://img.example/{0}.jpg".format(i), "width": 1, "height": 1}
                  for i in range(12)]
        api = FakeIngestApi([_card("1")], {"1": _detail("1", images=images)})
        with tempfile.TemporaryDirectory() as tmp:
            manifest = l2m.collect_manifest(api, user_id="u1", template_item_id="t1",
                                            limit=1, out_dir=tmp, batch_name="b",
                                            fetch_image=lambda url: b"img")
            self.assertEqual(len(manifest["items"][0]["images"]), 9)

    def test_writes_manifest_and_images_and_passes_publish_validation(self):
        api = self._api()
        with tempfile.TemporaryDirectory() as tmp:
            manifest = l2m.collect_manifest(api, user_id="u1", template_item_id="t1",
                                            limit=1, out_dir=tmp, batch_name="b",
                                            fetch_image=lambda url: b"img")
            path = l2m.write_manifest(os.path.join(tmp, "manifest_b.json"), manifest)
            self.assertTrue(os.path.exists(path))
            self.assertEqual(pb.validate_manifest(manifest), [])
            image_path = manifest["items"][0]["images"][0]
            self.assertTrue(os.path.exists(image_path))

    def test_skips_item_on_detail_error(self):
        api = self._api()
        api.details["0"] = RuntimeError("detail boom")
        with tempfile.TemporaryDirectory() as tmp:
            manifest = l2m.collect_manifest(api, user_id="u1", template_item_id="t1",
                                            limit=2, out_dir=tmp, batch_name="b",
                                            fetch_image=lambda url: b"img")
            self.assertEqual([i["sourceItemId"] for i in manifest["items"]], ["1"])
            self.assertEqual(len(manifest["skipped"]), 1)

    def test_skips_item_when_all_image_downloads_fail(self):
        api = self._api()

        def boom(url):
            raise RuntimeError("download boom")

        with tempfile.TemporaryDirectory() as tmp:
            manifest = l2m.collect_manifest(api, user_id="u1", template_item_id="t1",
                                            limit=1, out_dir=tmp, batch_name="b",
                                            fetch_image=boom)
            self.assertEqual(manifest["items"], [])
            self.assertEqual(len(manifest["skipped"]), 1)
            self.assertIn("图片", manifest["skipped"][0]["reason"])
```

（同文件另有 `test_extract_item_content_fields`、`test_extract_price_falls_back_to_min_price`、`test_main_without_cookie_returns_3`、`test_main_login_failure_returns_4` 四个用例，断言分别为字段提取、`minPrice` 回退、缺 Cookie 退出码 3、`get_token` 抛错时退出码 4。）
测试文件顶部：`sys.path.insert(0, SCRIPTS)` 后 `import publish_batch as pb`、`import link_to_manifest as l2m`。

- [ ] **Step 2: 运行测试确认失败**

Run: `python tests\test_link_to_manifest.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'link_to_manifest'`

- [ ] **Step 3: 实现 `scripts/link_to_manifest.py`**

要点：
- `normalize_title`：去零宽字符 → 换行替换为空格 → 连续空白压成一个 → strip → 超 30 字符截断；任一改动写入 warnings。
- `extract_item_content`：取 `data.itemDO`；`soldPrice` 缺失用 `minPrice`；`imageInfos` 转 `{"url","width","height"}`；`categoryId` 转字符串。
- `download_images`：`fetch_image(url)` 取 bytes；超过 `MAX_IMAGE_BYTES` 的图片跳过；文件名 `1.<ext>`，扩展名按 URL 后缀推断（未知后缀用 `.jpg`）；最多 `max_images` 张。**部分失败**保留成功的并返回警告，**全部失败**抛异常由 `collect_manifest` 记入 `skipped`（reason 含「图片」）。
- `collect_manifest`：`call(lambda: api.get_token())` 验登录 → `get_item_edit_detail(template_item_id)` 取 `itemCatDTO.catId` → 列表取前 N（或 `item_ids`）→ itemId 去重 → 逐条详情/提取/规范化/类目比对/下载图片 → 组装 manifest（`templateItemId` 写回清单）；单条异常记入 `skipped` 继续。
- `main`：解析 Cookie（`resolve_cookie` + `ensure_bootstrap_token`）→ 延迟导入 `XianyuApis` → `collect_manifest` → `write_manifest` → 打印条目数/跳过原因/清单路径；退出码 0/2/3/4。

- [ ] **Step 4: 运行测试确认通过**

Run: `python tests\test_link_to_manifest.py -v`
Expected: `Ran 14 tests ... OK`

- [ ] **Step 5: Commit**

```bash
git add scripts/link_to_manifest.py tests/test_link_to_manifest.py
git commit -m "feat(ingest): collect profile items into publish manifest"
```

---

### Task 10: 采集集成测试 + 文档与示例清单更新

**Files:**
- Create: `tests/test_link_to_manifest_integration.py`
- Modify: `docs/publish_batch_runbook.md`
- Modify: `scripts/publish_manifest.example.json`

**Interfaces:**
- Consumes: Task 9 的 `extract_item_content` / `normalize_title`；Task 8 的 runbook 与示例清单；真实 `XianyuApis`
- Produces: 无（测试与文档）

- [ ] **Step 1: 写采集集成测试（缺依赖时 skip）**

```python
try:
    from pyxianyu.xianyu_apis import XianyuApis
    _HAS = True
except Exception:
    _HAS = False

@unittest.skipUnless(_HAS, "pyxianyu 依赖未安装")
class IngestIntegrationTest(unittest.TestCase):
    def test_extract_content_from_real_detail_api(self):
        api = XianyuApis({"unb": "1", "_m_h5_tk": "tk_1700000000000"}, "dev-id")
        detail_payload = {"ret": ["SUCCESS::调用成功"], "data": {"itemDO": {
            "itemId": "123", "title": "示例标题", "desc": "示例描述",
            "categoryId": 50023914, "soldPrice": "3.99",
            "imageInfos": [{"url": "https://img.example/1.jpg", "width": 800, "height": 600}],
        }}}

        class _Resp:
            status_code = 200
            url = "u"
            cookies = {}
            def json(self):
                return detail_payload
            def raise_for_status(self):
                pass

        api.client.post_json = (lambda url, params, data_val, headers=None, verify=None:
                                _Resp())
        payload = api.get_item_info("123")
        content = l2m.extract_item_content(payload["data"])
        self.assertEqual(content["sourceItemId"], "123")
        self.assertEqual(content["title"], "示例标题")
        self.assertEqual(content["categoryId"], "50023914")
        self.assertEqual(content["priceYuan"], "3.99")
        self.assertEqual(len(content["images"]), 1)
```

文件顶部与 Task 7 的集成测试一致：把 `SCRIPTS` 加入 `sys.path` 后 `import link_to_manifest as l2m`。

- [ ] **Step 2: 本机运行（预期 skip）**

Run: `py -3.13 tests\test_link_to_manifest_integration.py -v`
Expected: `Ran 1 test ... OK (skipped=1)`

- [ ] **Step 3: 有依赖环境运行**

Run: `py -3.13 tests\test_link_to_manifest_integration.py -v`
Expected: `Ran 1 test ... OK`

- [ ] **Step 4: 更新 runbook 与示例清单**

`docs/publish_batch_runbook.md` 增加「阶段 A：采集」章节，命令链：
1. `python scripts\link_to_manifest.py --profile-url "<个人主页链接>" --template-item-id <模板商品ID> --limit 5`
2. 打开 `data/manifest_<batch>.json`，核对 `items[].warnings` 与 `skipped`
3. 后续沿用原发布 runbook（dry-run → 1 条 → 3–5 条）

`scripts/publish_manifest.example.json` 增加可选字段 `sourceItemId` 与顶层 `skipped` 示例数组，保持可被 `--check-only --ignore-images` 校验通过。

- [ ] **Step 5: 验证文档命令可执行**

Run: `python scripts\publish_batch.py --check-only --ignore-images --manifest scripts\publish_manifest.example.json`
Expected: 退出码 0

- [ ] **Step 6: Commit**

```bash
git add tests/test_link_to_manifest_integration.py docs/publish_batch_runbook.md scripts/publish_manifest.example.json
git commit -m "test(ingest): integration test and full-flow runbook"
```

---

### Task 11: 真实小批量执行（人工门禁，非 TDD）

**Files:**
- 运行时产物：`data/manifest_<batch>.json`、`data/ingest/<itemId>/`、`data/publish_payloads_<batch>/`、`data/publish_state_<batch>.json`、`data/publish_report_<batch>_<ts>.json`

**Interfaces:**
- Consumes: Task 9/10 的采集 CLI 与 runbook、Task 1–8 的发布 CLI
- Produces: 一份真实发布报告 + 人工确认的结论

**前置**：用户提供完整登录 Cookie（`XIANYU_COOKIE`）；用户确认链接归属与内容合规风险由自己承担；用户明确同意产生真实商品。

- [ ] **Step 1: 采集（只读 + 下载图片）**

Run: `python scripts\link_to_manifest.py --profile-url "<个人主页链接>" --template-item-id <模板商品ID> --limit 5`
Expected: 退出码 0；打印清单路径与条目数；`skipped` 为空或已列出原因；`data/ingest/<itemId>/` 有图片。

- [ ] **Step 2: 人工核对清单**

打开 `data/manifest_<batch>.json`，逐条核对标题（是否被截断、`warnings` 内容）、价格、图片、描述；必要时手工编辑后保存。

- [ ] **Step 3: dry-run 全批**

Run: `python scripts\publish_batch.py --manifest data\manifest_<batch>.json --out-dir data`
Expected: 退出码 0；`data/publish_payloads_<batch>/*.json` 条数 == 清单条数；payload 中 `itemTextDTO.title` 与 `desc` 首行相等。

- [ ] **Step 4: 真实发布 1 条**

Run: `python scripts\publish_batch.py --manifest data\manifest_<batch>.json --out-dir data --confirm --limit 1`
Expected: 退出码 0；报告 `published=1`；到店铺前台核对标题/价格/图片。

- [ ] **Step 5: 等 2 分钟观察**

检查：商品可正常打开、无「审核中/已下架」异常。出现异常则记录并停止，不继续发。

- [ ] **Step 6: 发布剩余条目（总 3–5 条）**

Run: `python scripts\publish_batch.py --manifest data\manifest_<batch>.json --out-dir data --confirm --limit 5`
Expected: 状态文件跳过已发布条目；报告 `published` 累计 3–5；`rolledBack`/`failed` 为 0 或已记录原因。

- [ ] **Step 7: 收尾与记录**

- 出现 `rolled_back`：到店铺「已下架」删除对应商品。
- 记录最终报告路径、成功条数、观察到的时间间隔/风控信号。
- 退出闲鱼登录，使本次 Cookie 失效。

---

## Self-Review（写完后自查，已内联修正）

1. **Spec coverage**：采集（Task 9/10）、发布（Task 1–8）、全流程顺序（Task 11）、平台事实（Task 2 首行标题、Task 3 令牌重试、Task 5 上传/自检/回滚、Task 9 详情提取）、内容与合规权责（Global Constraints + Task 9/11）、输入契约（Task 1 + Task 9 manifest 生成）、流程与状态机（Task 4/6）、退出码（Task 6/9）、测试策略（Task 7/10 + runbook）。均有对应任务。
2. **Step scan**：每步一个动作；测试步骤给断言；实现步骤给签名与关键值；无 "TBD / 处理边界情况" 类空话。
3. **Type consistency**：`link_to_manifest` 复用 `publish_batch` 的常量与 `validate_manifest`/`call_with_token_retry`，生成的 manifest 直接满足 Task 1 校验（Task 9 测试用 `pb.validate_manifest(manifest) == []` 钉住）；`publish_one` 入参与 `run_batch` 调用一致；`BatchState.mark(key, status, **fields)` 在 Task 5/6 用法一致。
4. **Review Focus**：5 条分别由 Task 9（标题规范化、类目不一致、图片失败/超限）、Task 5（发布后标题/状态异常回滚）、Task 4（publishing 断点）的测试覆盖。
5. **Proportion**：本计划以签名 + 断言为主，未转写实现 body。
