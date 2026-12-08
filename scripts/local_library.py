#!/usr/bin/env python3
"""本地 PDF 资料库：扫描提取结果 → 生成上架草稿 → 批量发布。

配合 serve_workbench.py 使用。本模块依赖 serve_workbench 中的
XianyuClient / build_publish_payload / normalize_title，因此只能在
serve_workbench 模块加载完成后延迟导入（见 State.__init__）。

上架链路：
    文件夹/提取内容/处理报告.json + 首页/简介/目录图
        → 结构化标题、描述、价格
        → 上传图片 → 用自己商品的 editDetail 当模板发布 → 自检 → 失败下架
"""
from __future__ import annotations

import glob as globlib
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import quote

import serve_workbench as wb

DATA_DIR = wb.DATA_DIR
CONFIG_PATH = os.path.join(DATA_DIR, "local_config.json")
EXTRACT_DIR = "提取内容"
REPORT_NAME = "处理报告.json"
BOOKS_NAME = "books.json"
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
MAX_BATCH = 50
TITLE_LIMIT = 30
DESC_LIMIT = 2000

DEFAULT_DESC_TEMPLATE = (
    "《{书名}》\n"
    "{信息行}\n"
    "\n"
    "【内容】PDF 电子版资料，含封面与正文预览，拍下后发网盘下载链接。\n"
    "【说明】虚拟资料，介意勿拍，售出不退"
)

DEFAULT_CONFIG = {
    "templateItemId": "",
    "defaultPrice": "9.90",
    "intervalSeconds": 6,
    "titleSuffix": "PDF电子版",
    "descTemplate": DEFAULT_DESC_TEMPLATE,
}

PENDING_VALUES = {"", "待核对", "unknown", "none", "null", "—", "-"}


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------

def _clean(value) -> str:
    text = str(value or "").replace("​", "")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _known(value) -> bool:
    return _clean(value).lower() not in PENDING_VALUES


def _title_from_filename(path: Path) -> str:
    return re.sub(r"^\d+[_\-\s]*", "", path.stem).strip()


def _valid_price(text: str) -> bool:
    try:
        value = float(text)
    except (TypeError, ValueError):
        return False
    return 0.01 <= value <= 9999.99


def _load_json(path: str) -> dict | list | None:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _find_pdfs(folder: Path, recursive: bool = False) -> list[Path]:
    it = folder.rglob("*.pdf") if recursive else folder.glob("*.pdf")
    return sorted(
        (p for p in it if p.is_file() and not p.name.startswith("~$")
         and EXTRACT_DIR not in p.parts),
        key=lambda p: p.name.lower(),
    )


def _match_images(image_dir: Path, stem: str, skip_intro: bool = False) -> list[str]:
    """按提取脚本的命名规则找图：首页 / 预览 / 内容简介 / 目录。"""
    if not image_dir.is_dir():
        return []
    safe = globlib.escape(stem)
    groups = [
        sorted(image_dir.glob(f"{safe}_首页.*")),
        sorted(image_dir.glob(f"{safe}_预览*.*")),
        [] if skip_intro else sorted(image_dir.glob(f"{safe}_内容简介*.*")),
        sorted(image_dir.glob(f"{safe}_目录*.*")),
    ]
    result: list[str] = []
    seen: set[str] = set()
    for group in groups:
        for path in group:
            if path.suffix.lower() not in IMAGE_EXTS:
                continue
            resolved = str(path.resolve())
            if resolved not in seen:
                seen.add(resolved)
                result.append(resolved)
    return result[: wb.MAX_IMAGES]


def _split_template(template: str, values: dict[str, str]) -> str:
    text = template or DEFAULT_DESC_TEMPLATE
    for key, value in values.items():
        text = text.replace("{" + key + "}", value)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ---------------------------------------------------------------------------
# 扫描 / 生成草稿
# ---------------------------------------------------------------------------

def scan_library(folder: str, config: dict | None = None) -> dict:
    """扫描一个 PDF 文件夹，返回草稿列表。不访问网络。"""
    cfg = {**DEFAULT_CONFIG, **(config or {})}
    root = Path(os.path.abspath(os.path.expanduser(folder)))
    if not root.is_dir():
        raise wb.ApiError("local.scan", f"目录不存在：{root}")

    pdfs = _find_pdfs(root)
    extract_dir = root / EXTRACT_DIR
    report_path = extract_dir / REPORT_NAME
    books_path = extract_dir / BOOKS_NAME

    details: list[dict] = []
    report = _load_json(str(report_path)) if report_path.is_file() else None
    if isinstance(report, dict):
        raw_details = report.get("书籍")
        if isinstance(raw_details, list):
            details = [d for d in raw_details if isinstance(d, dict)]
    if not details and books_path.is_file():
        books = _load_json(str(books_path))
        if isinstance(books, list):
            # books.json 没有文件名，按提取脚本的排序规则与 PDF 一一对应
            for index, book in enumerate(books):
                if not isinstance(book, dict):
                    continue
                filename = pdfs[index].name if index < len(pdfs) else ""
                details.append({"文件名": filename, "书籍": book})

    by_name = {str(d.get("文件名") or ""): d for d in details if d.get("文件名")}
    drafts: list[dict] = []

    for index, pdf in enumerate(pdfs):
        detail = by_name.get(pdf.name)
        if detail is None and len(details) == len(pdfs):
            detail = details[index]
        detail = detail or {}

        book = detail.get("书籍") if isinstance(detail.get("书籍"), dict) else {}
        book_title = _clean(book.get("书名")) or _title_from_filename(pdf)
        author = _clean(book.get("作者")) if _known(book.get("作者")) else ""
        wordcount = _clean(book.get("字数")) if _known(book.get("字数")) else ""
        list_price = _clean(book.get("定价")) if _known(book.get("定价")) else ""

        detail_warnings = detail.get("警告") if isinstance(detail.get("警告"), list) else []
        intro_is_fallback = any("已回退" in str(item) for item in detail_warnings)
        images = _match_images(extract_dir, pdf.stem, skip_intro=intro_is_fallback)

        warnings: list[str] = []
        if not book:
            warnings.append(
                "提取进行中或缺少书目信息" if images else "未找到提取结果（先点「一键提取」）"
            )
        elif str(detail.get("状态") or "") == "failed":
            warnings.append("PDF 提取失败，请核对原文件")
        if not author:
            warnings.append("未识别到作者")
        if not list_price:
            warnings.append("未识别到定价")
        if not images:
            warnings.append("缺少封面图（先运行提取）")

        suffix = _clean(cfg.get("titleSuffix"))
        title = book_title
        if suffix and len(book_title) + 1 + len(suffix) <= TITLE_LIMIT:
            title = f"{book_title} {suffix}"
        normalized_title = wb.normalize_title(title)
        if normalized_title != title:
            warnings.append(f"标题超过 {TITLE_LIMIT} 字，已截断")
        if len(book_title) > TITLE_LIMIT:
            warnings.append("书名本身超过 30 字，标题已按平台上限截断")

        info_lines: list[str] = []
        if author:
            info_lines.append(f"作者：{author}")
        if wordcount:
            info_lines.append(f"字数：{wordcount}")
        if list_price:
            info_lines.append(f"定价：{list_price}")
        desc = _split_template(str(cfg.get("descTemplate") or ""), {
            "书名": book_title,
            "信息行": "\n".join(info_lines),
        })[:DESC_LIMIT]

        price = _clean(cfg.get("defaultPrice")) or DEFAULT_CONFIG["defaultPrice"]
        if not _valid_price(price):
            price = DEFAULT_CONFIG["defaultPrice"]

        key = "local-" + hashlib.sha1(pdf.name.encode("utf-8")).hexdigest()[:12]
        drafts.append({
            "key": key,
            "file": pdf.name,
            "bookTitle": book_title,
            "author": author,
            "wordcount": wordcount,
            "listPrice": list_price,
            "title": normalized_title,
            "desc": desc,
            "priceYuan": price,
            "images": images,
            "imageUrls": ["/api/local/image?path=" + quote(path, safe="") for path in images],
            "warnings": warnings,
            "ready": bool(images) and 1 <= len(normalized_title) <= TITLE_LIMIT and _valid_price(price),
        })

    return {
        "folder": str(root),
        "pdfCount": len(pdfs),
        "hasReport": report_path.is_file() or books_path.is_file(),
        "extractDir": str(extract_dir),
        "drafts": drafts,
    }


def load_config() -> dict:
    raw = _load_json(CONFIG_PATH)
    cfg = dict(DEFAULT_CONFIG)
    if isinstance(raw, dict):
        for key in DEFAULT_CONFIG:
            if key in raw and raw[key] is not None:
                cfg[key] = raw[key]
    try:
        cfg["intervalSeconds"] = max(1.0, float(cfg.get("intervalSeconds") or 6))
    except (TypeError, ValueError):
        cfg["intervalSeconds"] = 6
    return cfg


def save_config(patch: dict) -> dict:
    cfg = load_config()
    for key in DEFAULT_CONFIG:
        if key in patch and patch[key] is not None:
            cfg[key] = patch[key]
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=2)
    return cfg


# ---------------------------------------------------------------------------
# 本地资料库任务
# ---------------------------------------------------------------------------

class LocalLibrary:
    def __init__(self, client) -> None:
        self.client = client
        self.lock = threading.Lock()
        self.folder = ""
        self.drafts: list[dict] = []
        self.scan_warning = ""
        self.extract = {
            "status": "idle", "folder": "", "lines": [], "error": "", "progress": "",
        }
        self.publish_status = "idle"
        self.publish_order: list[str] = []
        self.publish_results: dict[str, dict] = {}
        self.publish_summary = {"total": 0, "published": 0, "rolledBack": 0, "failed": 0}
        self.publish_error = ""

    # ---------- 配置 ----------
    def config(self) -> dict:
        return load_config()

    def update_config(self, patch: dict) -> dict:
        return save_config(patch)

    # ---------- 扫描 ----------
    def scan(self, folder: str) -> dict:
        cfg = load_config()
        result = scan_library(folder, cfg)
        with self.lock:
            self.folder = result["folder"]
            self.drafts = result["drafts"]
            self.scan_warning = ""
        return result

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "folder": self.folder,
                "drafts": list(self.drafts),
                "warning": self.scan_warning,
                "config": load_config(),
                "extract": dict(self.extract),
                "publish": self.publish_snapshot_unlocked(),
            }

    def image_paths(self, key: str) -> list[str]:
        with self.lock:
            for draft in self.drafts:
                if draft["key"] == key:
                    return list(draft["images"])
        return []

    def resolve_image(self, raw_path: str) -> str:
        """只允许读取当前资料库 提取内容/ 下的图片。"""
        with self.lock:
            folder = self.folder
        if not folder:
            raise wb.ApiError("local.image", "尚未扫描资料库")
        root = os.path.abspath(os.path.join(folder, EXTRACT_DIR))
        path = os.path.abspath(raw_path)
        try:
            inside = os.path.commonpath([path, root]) == root
        except ValueError:
            inside = False
        if not inside:
            raise wb.ApiError("local.image", "图片不在资料库目录内")
        if os.path.splitext(path)[1].lower() not in IMAGE_EXTS:
            raise wb.ApiError("local.image", "不支持的图片格式")
        if not os.path.isfile(path):
            raise wb.ApiError("local.image", "图片不存在")
        return path

    # ---------- 一键提取 ----------
    def start_extract(self, folder: str) -> dict:
        root = os.path.abspath(os.path.expanduser(folder))
        if not os.path.isdir(root):
            raise wb.ApiError("local.extract", f"目录不存在：{root}")
        with self.lock:
            if self.extract["status"] == "running":
                raise wb.ApiError("local.extract", "已有提取任务在运行")
            self.extract = {
                "status": "running", "folder": root, "lines": [],
                "error": "",
                "progress": "启动中（首次会下载 PDF 依赖，约 1–2 分钟）…",
            }
        threading.Thread(target=self._run_extract, args=(root,), daemon=True).start()
        return {"started": True, "folder": root}

    def extract_snapshot(self) -> dict:
        with self.lock:
            return dict(self.extract)

    def _run_extract(self, folder: str) -> None:
        script = os.path.join(wb.ROOT, "scripts", "pdf_batch_extract.py")
        uv = shutil.which("uv") or shutil.which("uv.exe")
        if not uv:
            with self.lock:
                self.extract["status"] = "error"
                self.extract["error"] = "未找到 uv，无法自动安装 PDF 依赖；请安装 uv 或手动运行提取脚本"
            return
        if not os.path.isfile(script):
            with self.lock:
                self.extract["status"] = "error"
                self.extract["error"] = f"提取脚本不存在：{script}"
            return
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        # 只 OCR 前 6 页：版权页/目录都在这里，翻更多页只会显著拖慢速度
        cmd = [uv, "run", "--no-project", script, folder,
               "--chunk-size", "6", "--max-scan-pages", "6",
               "--image-format", "jpg"]
        try:
            proc = subprocess.Popen(
                cmd, cwd=wb.ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", env=env,
            )
        except OSError as exc:
            with self.lock:
                self.extract["status"] = "error"
                self.extract["error"] = f"启动提取失败：{exc}"
            return

        assert proc.stdout is not None
        for line in proc.stdout:
            text = line.rstrip()
            if not text:
                continue
            with self.lock:
                self.extract["lines"] = (self.extract["lines"] + [text])[-80:]
                match = re.search(r"\[(\d+)/(\d+)\]", text)
                if match:
                    self.extract["progress"] = f"{match.group(1)} / {match.group(2)}"
                elif "完成" in text or "书籍 JSON" in text:
                    self.extract["progress"] = text
        code = proc.wait()
        with self.lock:
            if code == 0:
                self.extract["status"] = "done"
                self.extract["progress"] = "提取完成"
            else:
                self.extract["status"] = "error"
                self.extract["error"] = f"提取进程退出码 {code}，详见日志"
        if code == 0:
            try:
                self.scan(folder)
            except Exception as exc:  # noqa: BLE001
                with self.lock:
                    self.scan_warning = f"提取完成但重新扫描失败：{exc}"

    # ---------- 模板商品 ----------
    def list_templates(self) -> list[dict]:
        if not self.client.session_ok():
            raise wb.ApiError("local.templates", "登录态已过期，请重新扫码登录")
        items: list[dict] = []
        seen: set[str] = set()
        for page in range(1, 6):
            body = self.client.mtop(
                "mtop.idle.web.xyh.item.list",
                {"pageNumber": page, "userId": self.client.unb(), "pageSize": 20,
                 "needGroupInfo": page == 1},
                log_id="local_own_items",
            )
            page_data = body.get("data") or {}
            cards = page_data.get("cardList") or []
            for card in cards:
                item = wb.card_to_item(card)
                if not item or item["sourceItemId"] in seen:
                    continue
                seen.add(item["sourceItemId"])
                items.append({
                    "itemId": item["sourceItemId"],
                    "title": item["title"],
                    "priceYuan": item["priceYuan"],
                    "picUrl": item["picUrl"],
                    "statusLabel": item["statusLabel"],
                })
            if not page_data.get("nextPage") or not cards:
                break
            time.sleep(0.3)
        return items

    def _template(self, item_id: str) -> dict:
        if not item_id:
            raise wb.ApiError("local.template", "请先选择模板商品（你已成功发布的虚拟资料）")
        detail = self.client.mtop(
            "mtop.idle.pc.idleitem.editDetail", {"itemId": str(item_id)},
            log_id="local_template",
        )
        data = detail.get("data") or {}
        if not data.get("itemCatDTO"):
            raise wb.ApiError("local.template", "模板商品详情为空或不完整，请换一个商品")
        return data

    # ---------- 校验 / 预检 ----------
    def _merge_items(self, overrides: list[dict]) -> list[dict]:
        with self.lock:
            by_key = {draft["key"]: dict(draft) for draft in self.drafts}
        merged: list[dict] = []
        for raw in overrides:
            if not isinstance(raw, dict):
                continue
            key = str(raw.get("key") or "").strip()
            draft = by_key.get(key)
            if not draft:
                continue
            if raw.get("title") is not None:
                draft["title"] = wb.normalize_title(str(raw.get("title") or ""))
            if raw.get("desc") is not None:
                draft["desc"] = str(raw.get("desc") or "")[:DESC_LIMIT]
            if raw.get("priceYuan") is not None:
                draft["priceYuan"] = str(raw.get("priceYuan") or "").strip()
            merged.append(draft)
        return merged

    def _problems(self, draft: dict) -> list[str]:
        problems: list[str] = []
        if not draft.get("title"):
            problems.append("标题为空")
        elif len(draft["title"]) > TITLE_LIMIT:
            problems.append(f"标题超过 {TITLE_LIMIT} 字")
        if not _valid_price(draft.get("priceYuan") or ""):
            problems.append("价格需在 0.01–9999.99 之间")
        images = [p for p in draft.get("images") or [] if os.path.isfile(p)]
        if not images:
            problems.append("没有可用封面图")
        elif len(images) > wb.MAX_IMAGES:
            problems.append(f"图片超过 {wb.MAX_IMAGES} 张")
        if len(draft.get("desc") or "") > DESC_LIMIT:
            problems.append(f"描述超过 {DESC_LIMIT} 字")
        return problems

    def preflight(self, overrides: list[dict], template_item_id: str) -> dict:
        merged = self._merge_items(overrides)
        checks = []
        for draft in merged:
            problems = self._problems(draft)
            checks.append({
                "key": draft["key"],
                "title": draft["title"],
                "priceYuan": draft["priceYuan"],
                "status": "ok" if not problems else "invalid",
                "problems": problems,
            })
        template_error = ""
        try:
            self._template(template_item_id)
        except Exception as exc:  # noqa: BLE001
            template_error = str(exc)
        return {
            "ok": not template_error and all(c["status"] == "ok" for c in checks),
            "templateError": template_error,
            "checks": checks,
            "count": len(checks),
        }

    # ---------- 发布 ----------
    def publish_snapshot_unlocked(self) -> dict:
        return {
            "status": self.publish_status,
            "order": list(self.publish_order),
            "results": dict(self.publish_results),
            "summary": dict(self.publish_summary),
            "error": self.publish_error,
        }

    def publish_snapshot(self) -> dict:
        with self.lock:
            return self.publish_snapshot_unlocked()

    def start_publish(self, overrides: list[dict], template_item_id: str,
                      interval_seconds: float, dry_run: bool = False) -> dict:
        if not self.client.session_ok():
            raise wb.ApiError("local.publish", "登录态已过期，请重新扫码登录")
        merged = self._merge_items(overrides)
        if not merged:
            raise wb.ApiError("local.publish", "没有可发布的条目")
        if len(merged) > MAX_BATCH:
            raise wb.ApiError("local.publish", f"单批最多 {MAX_BATCH} 条")
        invalid = [(d["title"], self._problems(d)) for d in merged if self._problems(d)]
        if invalid:
            title, problems = invalid[0]
            raise wb.ApiError("local.publish", f"「{title}」不满足发布条件：{'；'.join(problems)}")
        template = self._template(template_item_id)
        check = self.client.mtop("mtop.idle.pc.idleitem.prepublish.check", {},
                                 log_id="local_prepublish")
        if str((check.get("data") or {}).get("limited")).lower() == "true":
            raise wb.ApiError("local.publish", "当前账号被限制发布，请先处理平台提示")
        if dry_run:
            return {"started": False, "dryRun": True, "count": len(merged)}
        with self.lock:
            if self.publish_status == "running":
                raise wb.ApiError("local.publish", "已有发布任务在运行")
            self.publish_status = "running"
            self.publish_order = [d["key"] for d in merged]
            self.publish_results = {
                d["key"]: {"key": d["key"], "title": d["title"],
                           "priceYuan": d["priceYuan"], "status": "queued"}
                for d in merged
            }
            self.publish_summary = {"total": len(merged), "published": 0,
                                    "rolledBack": 0, "failed": 0}
            self.publish_error = ""
        items = {d["key"]: d for d in merged}
        threading.Thread(target=self._run_publish,
                         args=(items, list(self.publish_order), template,
                               max(1.0, float(interval_seconds or 6))),
                         daemon=True).start()
        return {"started": True, "count": len(merged)}

    def _set_stage(self, key: str, status: str) -> None:
        with self.lock:
            entry = self.publish_results.setdefault(
                key, {"key": key, "title": "", "priceYuan": "", "status": "queued"})
            entry["status"] = status

    def _upload_image(self, path: str, index: int) -> dict:
        ext = Path(path).suffix.lower()
        ctype = {".png": "image/png", ".webp": "image/webp"}.get(ext, "image/jpeg")
        with open(path, "rb") as fh:
            raw = fh.read()
        upload = self.client.session.post(
            "https://stream-upload.goofish.com/api/upload.api",
            params={"floderId": "0", "appkey": "xy_chat", "_input_charset": "utf-8"},
            headers={"accept": "*/*", "origin": "https://www.goofish.com",
                     "referer": "https://www.goofish.com/", "user-agent": wb.UA},
            files={"file": (f"item{index + 1}{ext}", raw, ctype)},
            verify=False, timeout=90,
        )
        upload.raise_for_status()
        obj = upload.json().get("object") or {}
        if not obj.get("url"):
            raise wb.ApiError("local.upload", f"图片上传返回为空：{os.path.basename(path)}")
        pix = obj.get("pix") or "800x800"
        width, height = (pix.split("x") + ["800"])[:2]
        return {"url": obj["url"], "width": width, "height": height}

    def _publish_one(self, template: dict, draft: dict) -> dict:
        client = self.client
        key = draft["key"]
        title = draft["title"]
        try:
            paths = [p for p in draft["images"] if os.path.isfile(p)][: wb.MAX_IMAGES]
            if not paths:
                raise wb.ApiError("local.publish", "没有可用封面图")
            self._set_stage(key, "uploading")
            uploaded = [self._upload_image(path, index)
                        for index, path in enumerate(paths)]
            self._set_stage(key, "publishing")
            payload = wb.build_publish_payload(template, {
                "title": title,
                "desc": draft.get("desc") or "",
                "soldPrice": draft["priceYuan"],
            }, uploaded)
            payload["uniqueCode"] = uuid.uuid4().hex
            payload["bizcode"] = "pcMainPublish"
            payload["publishScene"] = "pcMainPublish"
            payload["sourceId"] = "publish"
            published = client.mtop(
                "mtop.idle.pc.idleitem.publish", payload,
                spm_cnt="a21ybx.publish.0.0", spm_pre="a21ybx.publish.0.0",
                log_id="local_publish",
            )
            data = published.get("data") or {}
            item_id = str(data.get("itemId") or data.get("id") or "")
            if not item_id:
                raise wb.ApiError("local.publish", "发布返回没有 itemId", published)

            self._set_stage(key, "verifying")
            time.sleep(1.6)
            verify = client.mtop("mtop.taobao.idle.pc.detail", {"itemId": item_id},
                                 log_id="local_verify")
            verified = (verify.get("data") or {}).get("itemDO") or {}
            actual = (verified.get("title") or "").strip()
            status = str(verified.get("itemStatus"))
            truncated = bool(actual) and actual != title and title.startswith(actual)
            if (actual != title and not truncated) or status == "-2":
                client.mtop("mtop.taobao.idle.item.downshelf", {"itemId": item_id},
                            version="2.0", log_id="local_rollback")
                return {"key": key, "title": title, "priceYuan": draft["priceYuan"],
                        "status": "rolled_back", "itemId": item_id,
                        "error": f"自检失败（标题={actual!r} 状态={status}），已下架"}
            note = f"平台把标题截断为 {len(actual)} 字" if truncated else ""
            return {"key": key, "title": title, "priceYuan": draft["priceYuan"],
                    "status": "published", "itemId": item_id, "note": note}
        except Exception as exc:  # noqa: BLE001
            return {"key": key, "title": title, "priceYuan": draft.get("priceYuan", ""),
                    "status": "failed", "error": str(exc)}

    def _run_publish(self, items: dict[str, dict], order: list[str],
                     template: dict, interval: float) -> None:
        try:
            for index, key in enumerate(order):
                self._set_stage(key, "uploading")
                result = self._publish_one(template, items[key])
                with self.lock:
                    self.publish_results[key] = result
                    if result["status"] == "published":
                        self.publish_summary["published"] += 1
                    elif result["status"] == "rolled_back":
                        self.publish_summary["rolledBack"] += 1
                    else:
                        self.publish_summary["failed"] += 1
                if index + 1 < len(order):
                    time.sleep(interval + random.uniform(0, 2.0))
            with self.lock:
                self.publish_status = "done"
            self._write_report()
        except Exception as exc:  # noqa: BLE001
            with self.lock:
                self.publish_status = "error"
                self.publish_error = str(exc)
            self._write_report()

    def _write_report(self) -> None:
        with self.lock:
            report = {
                "folder": self.folder,
                "exportedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "summary": dict(self.publish_summary),
                "items": [self.publish_results[key] for key in self.publish_order
                          if key in self.publish_results],
            }
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            name = "local_publish_report_" + time.strftime("%Y%m%d_%H%M%S") + ".json"
            with open(os.path.join(DATA_DIR, name), "w", encoding="utf-8") as fh:
                json.dump(report, fh, ensure_ascii=False, indent=2)
        except OSError:
            pass
