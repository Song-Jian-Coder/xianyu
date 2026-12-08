#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["pymupdf"]
# ///
"""
批量处理一个文件夹里的 PDF：
  1. 定位每本书的 首页 / 内容简介页 / 目录页
  2. 提取 书名、作者、字数、定价
  3. 导出前置页图片
  4. 汇总生成 books.json + 处理报告.json

用法：
    uv run pdf_batch_extract.py "C:\\Users\\57424\\Desktop\\J_艺术 - 副本"
    uv run pdf_batch_extract.py "C:\\path\\to\\folder" --dpi 150 --max-scan-pages 60

依赖：
    - pymupdf            （脚本自动安装）
    - mineru-open-api    （扫描版 OCR，需要提前安装并在 PATH 中）
        uv tool install mineru-open-api
        或 npm i -g mineru-open-api

设计要点：
    - 扫描版 PDF：把每页栅格化并打上 "PAGE-0001" 标记，按 18 页分块 OCR，
      再按标记切回“每页文本”，用规则识别页面类型。
    - 文字版 PDF：直接用 PyMuPDF 提取每页文字，不走 OCR。
    - 自适应扫描窗口：默认最多扫 60 页，找到 内容简介 + 目录 且看到目录结束页后提前停止。
    - 可选人工覆盖：在输入目录放 overrides.json，按文件名覆盖识别结果。
        例如：{"1285061_游戏原画设计.pdf": {"作者": "游艺网教育部"}}
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    import pymupdf
except ImportError:  # 兼容旧包名
    import fitz as pymupdf

# 保证中文日志在 Windows 控制台不乱码
if hasattr(sys.stdout, "reconfigure"):
    # line_buffering：被工作台以管道方式启动时也能实时看到进度
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    sys.stderr.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

# Flash 模式限制：10 MB / 20 页；留一点余量
CHUNK_PAGES = 18
OCR_MAX_BYTES = int(9.5 * 1024 * 1024)

MARKER_RE = re.compile(r"P\s*A\s*G\s*E\s*[-_ ]*\s*0*(\d{1,4})", re.I)
AUTHOR_RE = re.compile(
    r"([\u4e00-\u9fa5A-Za-z][\u4e00-\u9fa5A-Za-z·•◎\. \t（）()\[\]【】]{0,28}?)[ \t]*(?:编\s*著|著)(?![名述作称录者])"
)
CIP_AUTHOR_RE = re.compile(r"[／/]\s*([^／/\n]{2,40}?)\s*(?:编\s*著|著)")

NOISE_AUTHOR = (
    "责任编辑", "主编", "封面", "出版", "清华", "版权", "所有",
    "侵权", "防伪", "本书", "作者", "图书在版",
)


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------

def compact(text: str) -> str:
    """去掉所有空白，用于关键词匹配。"""
    return re.sub(r"\s+", "", text)


def to_halfwidth_digits(text: str) -> str:
    return text.translate(str.maketrans("０１２３４５６７８９", "0123456789"))


def strip_nationality(text: str) -> str:
    return re.sub(
        r"[\[（(【]\s*(?:日|美|英|法|德|韩|俄|意|加|澳)\s*[\]）)】]",
        "",
        text,
    )


def title_from_filename(pdf_path: Path) -> str:
    """书名 = 文件名去掉扩展名、去掉开头的数字编号。"""
    return re.sub(r"^\d+[_\-\s]*", "", pdf_path.stem).strip()


def load_overrides(input_dir: Path) -> dict:
    """读取可选的 overrides.json，用于修正 OCR 识别错误。"""
    path = input_dir / "overrides.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        print(f"警告：overrides.json 解析失败：{exc}", file=sys.stderr)
        return {}


def find_pdfs(input_dir: Path, recursive: bool) -> list[Path]:
    it = input_dir.rglob("*.pdf") if recursive else input_dir.glob("*.pdf")
    return sorted(
        (p for p in it if p.is_file() and not p.name.startswith("~$")),
        key=lambda p: p.name.lower(),
    )


def detect_text_layer(doc, sample_pages: int = 12) -> bool:
    pages = min(sample_pages, len(doc))
    if pages == 0:
        return False
    with_text = sum(
        1 for i in range(pages)
        if len(doc[i].get_text("text").strip()) > 30
    )
    return with_text >= max(2, int(pages * 0.3))


# ---------------------------------------------------------------------------
# 扫描版：栅格化分块 + 页码标记 + OCR
# ---------------------------------------------------------------------------

def build_chunk(doc, start: int, end: int, out_pdf: Path,
                dpi: int = 150, quality: int = 80) -> int:
    """把 [start, end] 页栅格化成一个带 PAGE 标记的小 PDF。"""
    new = pymupdf.open()
    try:
        for pno in range(start, end + 1):
            page = doc[pno - 1]
            pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB)
            img = pix.tobytes("jpeg", jpg_quality=quality)

            w_pt = pix.width * 72.0 / dpi
            h_pt = pix.height * 72.0 / dpi
            p = new.new_page(width=w_pt, height=h_pt)
            p.insert_image(p.rect, stream=img)

            bar_h = max(22.0, h_pt * 0.045)
            fs = min(30.0, bar_h * 0.68)
            label = f"PAGE-{pno:04d}"

            # 顶部标记
            p.draw_rect(pymupdf.Rect(0, 0, w_pt, bar_h),
                        color=None, fill=(1, 1, 1), overlay=True)
            p.insert_text((12, bar_h * 0.72), label,
                          fontsize=fs, fontname="helv", color=(0, 0, 0))

            # 底部标记（双保险，OCR 漏掉一个还有另一个）
            y0 = h_pt - bar_h
            p.draw_rect(pymupdf.Rect(0, y0, w_pt, h_pt),
                        color=None, fill=(1, 1, 1), overlay=True)
            p.insert_text((12, y0 + bar_h * 0.72), label,
                          fontsize=fs, fontname="helv", color=(0, 0, 0))

        if out_pdf.exists():
            out_pdf.unlink()
        new.save(out_pdf, garbage=4, deflate=True)
    finally:
        new.close()
    return out_pdf.stat().st_size


def build_chunk_under_limit(doc, start: int, end: int, out_pdf: Path) -> None:
    """如果分块超过 10 MB，自动降 DPI / 质量。"""
    for dpi, quality in ((150, 80), (130, 75), (110, 70)):
        size = build_chunk(doc, start, end, out_pdf, dpi, quality)
        if size <= OCR_MAX_BYTES:
            return
    raise RuntimeError(
        f"OCR 分块仍然过大（{out_pdf.stat().st_size / 1024 / 1024:.1f} MB），"
        "请减小 --chunk-size"
    )


def ocr_pdf(pdf_path: Path, out_md: Path, lang: str) -> str:
    exe = shutil.which("mineru-open-api")
    if not exe:
        raise RuntimeError(
            "未找到 mineru-open-api。请先安装：\n"
            "  uv tool install mineru-open-api\n"
            "  或 npm i -g mineru-open-api"
        )

    cmd = [exe, "flash-extract", str(pdf_path), "-o", str(out_md), "--language", lang]
    if exe.lower().endswith((".cmd", ".bat")):
        cmd = [os.environ.get("COMSPEC", "cmd.exe"), "/c"] + cmd

    last_err = ""
    for attempt in range(2):
        if out_md.exists():
            out_md.unlink()
        proc = subprocess.run(
            cmd, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=180,
        )
        if proc.returncode == 0 and out_md.exists():
            return out_md.read_text(encoding="utf-8")
        last_err = (proc.stderr or proc.stdout or "").strip()
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"OCR 失败：{last_err[:300]}")


def split_pages(markdown: str) -> dict[int, str]:
    """按 PAGE-0001 标记把整段 OCR 文本切回每页文本。"""
    matches = list(MARKER_RE.finditer(markdown))
    pages: dict[int, str] = {}
    last_pno = None
    for i, m in enumerate(matches):
        pno = int(m.group(1))
        end = matches[i + 1].start() if i + 1 < len(matches) else len(markdown)
        segment = markdown[m.end():end]
        if pno == last_pno:
            pages[pno] = pages.get(pno, "") + segment
        else:
            pages[pno] = pages.get(pno, "") + segment
            last_pno = pno
    return pages


# ---------------------------------------------------------------------------
# 页面类型识别
# ---------------------------------------------------------------------------

def find_intro_page(page_texts: dict[int, str]) -> int | None:
    # 1) 先找 CIP 页（编目数据 + 字数/定价/ISBN），最可靠
    for p in sorted(page_texts):
        c = compact(page_texts[p])
        if "图书在版编目" in c and ("字数" in c or "定价" in c or "isbn" in c.lower()):
            return p
    # 2) 标题就是“内容简介”
    for p in sorted(page_texts):
        if "内容简介" in compact(page_texts[p][:300]):
            return p
    # 3) 同时出现字数 + 定价
    for p in sorted(page_texts):
        c = compact(page_texts[p])
        if "字数" in c and "定价" in c:
            return p
    return None


def _toc_stats(text: str) -> tuple[bool, int, int, int]:
    head = text[:800]
    header = ("目录" in head) or ("CONTENTS" in head.upper())
    chapters = len(re.findall(r"第\s*\d+\s*章", text))
    dotted = len(re.findall(r"[\.·…]{3,}\s*\d+", text))
    numbered = len(re.findall(r"(?m)^\s*\d+(?:\.\d+){0,2}\s+\S", text))
    return header, chapters, dotted, numbered


def is_toc_start(text: str) -> bool:
    header, chapters, dotted, numbered = _toc_stats(text)
    if header:
        return True
    if dotted >= 3 and (numbered >= 3 or chapters >= 2):
        return True
    if numbered >= 8 and chapters >= 1:
        return True
    return False


def is_toc_continue(text: str) -> bool:
    header, chapters, dotted, numbered = _toc_stats(text)
    if header:
        return True
    if dotted >= 3:
        return True
    if numbered >= 4 and chapters >= 2:
        return True
    if numbered >= 8:
        return True
    return False


def find_toc_pages(page_texts: dict[int, str], after_page: int = 0) -> list[int]:
    toc: list[int] = []
    for p in sorted(page_texts):
        if p <= after_page:
            continue
        text = page_texts[p]
        if not toc:
            if is_toc_start(text):
                toc.append(p)
            continue
        if is_toc_continue(text):
            toc.append(p)
        else:
            break
    return toc


# ---------------------------------------------------------------------------
# 字段提取
# ---------------------------------------------------------------------------

def strip_known_title(text: str, title: str) -> str:
    """去掉已知书名，避免 AUTHOR_RE 把「书名+作者」整段吞掉。"""
    title = (title or "").strip()
    if not title:
        return text
    pattern = r"\s*".join(re.escape(ch) for ch in title)
    return re.sub(pattern, " ", text, flags=re.IGNORECASE)


def clean_author(raw: str) -> str | None:
    s = strip_nationality(raw)
    s = re.sub(r"(编\s*著|著)\s*$", "", s.strip())
    s = re.sub(r"^[\s：:，,、·•◎\-—]+", "", s)
    s = re.sub(r"[\s：:，,、·•◎\-—]+$", "", s)
    s = re.sub(r"\s+", "", s)
    if any(n in s for n in NOISE_AUTHOR):
        return None
    if not (2 <= len(s) <= 20):
        return None
    if not re.search(r"[\u4e00-\u9fa5A-Za-z]", s):
        return None
    return s


def _author_candidates(text: str, regex: re.Pattern) -> list[str]:
    out: list[str] = []
    for m in regex.finditer(strip_nationality(text)):
        name = clean_author(m.group(1))
        if name and name not in out:
            out.append(name)
    return out


def extract_author(cover_text: str, intro_text: str, all_text: str) -> tuple[str | None, list[str]]:
    cover_c = _author_candidates(cover_text, AUTHOR_RE)
    cip_c = _author_candidates(intro_text, CIP_AUTHOR_RE)
    intro_c = _author_candidates(intro_text, AUTHOR_RE)
    all_c = _author_candidates(all_text, AUTHOR_RE)

    all_candidates = []
    for c in cover_c + cip_c + intro_c + all_c:
        if c not in all_candidates:
            all_candidates.append(c)

    if cover_c:
        return cover_c[0], all_candidates
    if cip_c:
        return cip_c[0], all_candidates
    if intro_c:
        return intro_c[0], all_candidates
    if all_c:
        return all_c[0], all_candidates
    return None, all_candidates


def extract_wordcount(text: str) -> str | None:
    text = to_halfwidth_digits(text)
    m = re.search(r"字\s*数\s*[：:]\s*([0-9]+(?:\.[0-9]+)?)\s*千字", text)
    if m:
        return f"{m.group(1)}千字"
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*千字", text)
    return f"{m.group(1)}千字" if m else None


def extract_price(text: str) -> str | None:
    text = to_halfwidth_digits(text)
    m = re.search(r"定\s*价\s*[：:]\s*([0-9]+(?:\.[0-9]+)?)\s*元", text)
    if m:
        return f"{float(m.group(1)):.2f}元"
    return None


# ---------------------------------------------------------------------------
# 图片导出
# ---------------------------------------------------------------------------

def export_pages(doc, base: str, out_dir: Path, cover: int,
                 intro: int | None, toc: list[int], preview: list[int],
                 args) -> list[str]:
    created: list[str] = []
    ext = ".jpg" if args.image_format == "jpg" else ".png"

    def save(pno: int | None, label: str, idx: int | None = None, count: int = 1) -> None:
        if pno is None:
            return
        suffix = f"_{label}_{idx:02d}" if count > 1 and idx is not None else f"_{label}"
        path = out_dir / f"{base}{suffix}{ext}"
        if path.exists() and args.no_overwrite:
            return
        pix = doc[pno - 1].get_pixmap(dpi=args.dpi, colorspace=pymupdf.csRGB)
        if args.image_format == "jpg":
            path.write_bytes(pix.tobytes("jpeg", jpg_quality=92))
        else:
            pix.save(path)
        created.append(path.name)

    save(cover, "首页")
    save(intro, "内容简介")
    for i, p in enumerate(preview, 1):
        save(p, "预览", i, len(preview))
    for i, p in enumerate(toc, 1):
        save(p, "目录", i, len(toc))
    return created


# ---------------------------------------------------------------------------
# 单本处理
# ---------------------------------------------------------------------------

def process_pdf(pdf: Path, out_dir: Path, args) -> dict:
    title = title_from_filename(pdf)
    warnings: list[str] = []
    doc = pymupdf.open(pdf)
    try:
        total = len(doc)
        text_layer = detect_text_layer(doc)
        page_texts: dict[int, str] = {}
        raw_texts: list[str] = []
        ocr_chunks = 0

        if text_layer:
            limit = min(args.max_scan_pages, total)
            for i in range(limit):
                page_texts[i + 1] = doc[i].get_text("text")
        else:
            try:
                scanned = 0
                with tempfile.TemporaryDirectory(prefix="pdfextract_") as td:
                    tmp = Path(td)
                    while scanned < min(args.max_scan_pages, total):
                        start = scanned + 1
                        end = min(scanned + args.chunk_size, total, args.max_scan_pages)

                        chunk_pdf = tmp / f"chunk_{start:04d}_{end:04d}.pdf"
                        chunk_md = tmp / f"chunk_{start:04d}_{end:04d}.md"
                        build_chunk_under_limit(doc, start, end, chunk_pdf)
                        md = ocr_pdf(chunk_pdf, chunk_md, args.ocr_lang)
                        raw_texts.append(md)
                        got = split_pages(md)
                        if not got:
                            # 有些 OCR 会把页眉页脚裁掉，PAGE 标记随之丢失。
                            # 此时继续翻页也无法做页级定位，首块已含版权页/目录，直接停。
                            warnings.append(f"第 {start}-{end} 页 OCR 未返回 PAGE 标记")
                            ocr_chunks += 1
                            break
                        page_texts.update(got)
                        ocr_chunks += 1
                        scanned = end

                        intro_now = find_intro_page(page_texts)
                        toc_now = find_toc_pages(page_texts, after_page=intro_now or 0)
                        if intro_now is None and start == 1:
                            # 首块都没定位到版权/简介页，继续翻页基本是重复整本
                            warnings.append("页级定位不可靠，仅 OCR 首块用于提取元数据")
                            break
                        if intro_now and toc_now:
                            last_toc = max(toc_now)
                            if last_toc < max(page_texts) or last_toc >= total:
                                break
            except Exception as exc:  # noqa: BLE001
                # OCR 失败也要继续导出封面/预览图，元数据回退到文件名
                warnings.append(f"OCR 失败：{str(exc)[:160]}")

        intro = find_intro_page(page_texts)
        toc = find_toc_pages(page_texts, after_page=intro or 0)

        if intro == 1:
            # OCR 有时把版权信息并进封面页，避免把封面重复导出成“内容简介”
            warnings.append("内容简介页与封面相同")
            intro = None

        if intro is None:
            warnings.append("未找到内容简介页")
            if total >= 3:
                intro = 3
                warnings.append("已回退到第 3 页作为内容简介页")
        if not toc:
            warnings.append("未找到目录页")

        cover = 1
        cover_text = "\n".join(page_texts.get(p, "") for p in (1, 2))
        intro_text = page_texts.get(intro, "") if intro else ""
        all_text = "\n".join(page_texts.values())
        if raw_texts:
            # PAGE 标记丢失时 page_texts 为空：元数据仍可从整块 OCR 文本里找
            all_text = (all_text + "\n" + "\n".join(raw_texts)).strip()

        # 书名已知，先从文本里去掉，避免「书名+作者」被作者正则整段吞掉
        author, author_candidates = extract_author(
            strip_known_title(cover_text, title),
            strip_known_title(intro_text, title),
            strip_known_title(all_text, title),
        )
        if len(set(author_candidates)) > 1:
            warnings.append("作者存在多个候选：" + " / ".join(author_candidates[:5]))
        wordcount = extract_wordcount(intro_text) or extract_wordcount(all_text)
        price = extract_price(intro_text) or extract_price(all_text)

        if not author:
            warnings.append("未识别到作者")
        if not wordcount:
            warnings.append("未识别到字数")
        if not price:
            warnings.append("未识别到定价")

        # 目录页缺失时，用正文页当商品预览图（比版权页更适合上架）
        preview: list[int] = []
        if not toc:
            used = {cover, intro}
            for pno in (7, 13, 19, 25):
                if pno <= total and pno not in used:
                    preview.append(pno)
                if len(preview) >= 4:
                    break

        created = export_pages(doc, pdf.stem, out_dir, cover, intro, toc,
                               preview, args)

        book = {
            "书名": title,
            "作者": author or "待核对",
            "字数": wordcount or "待核对",
            "定价": price or "待核对",
        }
        return {
            "文件名": pdf.name,
            "页数": total,
            "文字层": text_layer,
            "OCR分块数": ocr_chunks,
            "首页": cover,
            "内容简介页": intro,
            "目录页": toc,
            "预览页": preview,
            "书籍": book,
            "导出文件数": len(created),
            "警告": warnings,
            "状态": "ok" if not warnings else "partial",
        }
    finally:
        doc.close()


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(
        description="批量提取 PDF 的首页/内容简介/目录页，并生成汇总书籍 JSON",
    )
    ap.add_argument("input_dir", help="包含 PDF 的本地文件夹")
    ap.add_argument("--output-subdir", default="提取内容", help="输出子文件夹名（默认：提取内容）")
    ap.add_argument("--dpi", type=int, default=150, help="导出图片 DPI（默认：150）")
    ap.add_argument("--image-format", choices=["png", "jpg"], default="png")
    ap.add_argument("--max-scan-pages", type=int, default=60, help="最多扫描多少页来定位前置页")
    ap.add_argument("--chunk-size", type=int, default=CHUNK_PAGES,
                    help="OCR 每块页数，不能超过 20（默认：18）")
    ap.add_argument("--ocr-lang", default="ch", help="OCR 语言（默认：ch）")
    ap.add_argument("--recursive", action="store_true", help="递归扫描子文件夹")
    ap.add_argument("--no-overwrite", action="store_true", help="跳过已存在的图片")
    args = ap.parse_args()

    input_dir = Path(args.input_dir).expanduser().resolve()
    if not input_dir.is_dir():
        print(f"错误：目录不存在：{input_dir}", file=sys.stderr)
        return 2

    out_dir = input_dir / args.output_subdir
    out_dir.mkdir(parents=True, exist_ok=True)

    args.chunk_size = max(1, min(args.chunk_size, 20))
    pdfs = [
        p for p in find_pdfs(input_dir, args.recursive)
        if out_dir.resolve() not in p.resolve().parents
    ]
    if not pdfs:
        print(f"未找到 PDF：{input_dir}")
        return 0

    print(f"输入目录：{input_dir}")
    print(f"输出目录：{out_dir}")
    print(f"待处理：{len(pdfs)} 本\n")

    overrides = load_overrides(input_dir)
    details: list[dict] = []
    books: list[dict] = []
    books_path = out_dir / "books.json"
    report_path = out_dir / "处理报告.json"

    def flush_outputs() -> None:
        """每处理完一本就落盘，中断后也能用已完成的封面和书目。"""
        books_path.write_text(
            json.dumps(books, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        report = {
            "输入目录": str(input_dir),
            "输出目录": str(out_dir),
            "PDF数量": len(pdfs),
            "成功数量": sum(1 for d in details if d["状态"] == "ok"),
            "部分成功数量": sum(1 for d in details if d["状态"] == "partial"),
            "失败数量": sum(1 for d in details if d["状态"] == "failed"),
            "书籍": details,
        }
        report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    for idx, pdf in enumerate(pdfs, 1):
        print(f"[{idx}/{len(pdfs)}] {pdf.name}")
        try:
            detail = process_pdf(pdf, out_dir, args)
        except Exception as exc:
            detail = {
                "文件名": pdf.name,
                "页数": None,
                "文字层": None,
                "OCR分块数": 0,
                "首页": 1,
                "内容简介页": None,
                "目录页": [],
                "书籍": {
                    "书名": title_from_filename(pdf),
                    "作者": "待核对",
                    "字数": "待核对",
                    "定价": "待核对",
                },
                "导出文件数": 0,
                "警告": [f"处理失败：{exc}"],
                "状态": "failed",
            }
            print(f"  失败：{exc}")

        b = detail["书籍"]
        ov = overrides.get(pdf.name)
        if isinstance(ov, dict):
            applied = False
            for key in ("书名", "作者", "字数", "定价"):
                if key in ov and str(ov[key]).strip():
                    b[key] = str(ov[key]).strip()
                    applied = True
            if applied:
                detail["警告"].append("已应用 overrides.json 人工覆盖")

        print(f"  文字层：{'是' if detail['文字层'] else '否'}"
              f" | 首页 p{detail['首页']}"
              f" | 内容简介 p{detail['内容简介页']}"
              f" | 目录 {detail['目录页']}")
        print(f"  作者：{b['作者']} | 字数：{b['字数']} | 定价：{b['定价']}"
              f" | 导出 {detail['导出文件数']} 张")
        for w in detail["警告"]:
            print(f"  ! {w}")

        details.append(detail)
        books.append(b)
        flush_outputs()
        print()

    print("=" * 50)
    print(f"完成：{len(books)} 本书")
    print(f"书籍 JSON：{books_path}")
    print(f"处理报告：{report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
