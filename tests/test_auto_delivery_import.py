"""《auto_delivery.merge_share_csv》 的离线单测。

覆盖夸克网盘「分享结果导出」CSV 的解析与合并语义：
    分享名 / 分享地址 / 提取码 → delivery_links.json 的 links 映射。

本文件不联网、不读真实 data/ 目录：所有合并都在内存 payload 上完成。
auto_delivery 依赖 websockets（可能未装），缺依赖时整组跳过。
"""
import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for path in (ROOT, SCRIPTS):
    if path not in sys.path:
        sys.path.insert(0, path)

try:
    import auto_delivery as ad
    IMPORT_ERROR = ""
except Exception as exc:  # noqa: BLE001 - 缺第三方依赖时跳过整组
    ad = None
    IMPORT_ERROR = f"{type(exc).__name__}: {exc}"

HEADER = "创建分享状态,分享名,分享地址,提取码,分享时间"
QUARK_TEXT = (
    "我用夸克网盘给你分享了「{name}」，点击链接或复制整段内容，"
    "打开「夸克APP」即可获取。\n链接：{url}"
)


def _csv(*rows: str, bom: bool = True) -> str:
    body = "\r\n".join([HEADER, *rows]) + "\r\n"
    return ("\ufeff" if bom else "") + body


def _row(name: str, url: str, *, status: str = "成功", code: str = "",
         timestamp: str = "2026/12/8 21:46") -> str:
    import csv as _csvmod
    import io
    buf = io.StringIO()
    writer = _csvmod.writer(buf, lineterminator="")
    writer.writerow([status, name, QUARK_TEXT.format(name=name, url=url), code, timestamp])
    return buf.getvalue()


class MergeShareCsvTest(unittest.TestCase):
    def setUp(self) -> None:
        if ad is None:
            self.skipTest(f"auto_delivery 不可导入：{IMPORT_ERROR}")
        self.addCleanup(self._noop)

    @staticmethod
    def _noop() -> None:
        return None

    def test_parses_multiline_cell_and_extracts_link(self) -> None:
        text = _csv(_row("2010_图说十二月花神.pdf", "https://pan.quark.cn/s/99973bc886f6"))
        result = ad.merge_share_csv(text, "分享结果导出-1.csv")

        entry = result["payload"]["links"]["2010_图说十二月花神.pdf"]
        self.assertEqual(entry["url"], "https://pan.quark.cn/s/99973bc886f6")
        self.assertEqual(entry["title"], "图说十二月花神")
        self.assertEqual(entry["code"], "")
        self.assertEqual((result["added"], result["updated"], result["skipped"]), (1, 0, 0))
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["source"], "分享结果导出-1.csv")

    def test_skips_row_whose_status_is_not_success(self) -> None:
        text = _csv(
            _row("A.pdf", "https://pan.quark.cn/s/aaa", status="失败"),
            _row("B.pdf", "https://pan.quark.cn/s/bbb"),
        )
        result = ad.merge_share_csv(text, "x.csv")

        self.assertNotIn("A.pdf", result["payload"]["links"])
        self.assertIn("B.pdf", result["payload"]["links"])
        self.assertEqual((result["added"], result["skipped"]), (1, 1))
        self.assertEqual(len(result["problems"]), 1)
        self.assertEqual(result["problems"][0]["row"], 1)
        self.assertIn("失败", result["problems"][0]["reason"])

    def test_reports_row_without_quark_link(self) -> None:
        text = _csv(
            _row("A.pdf", "https://pan.quark.cn/s/aaa"),
            _row("B.pdf", ""),
        )
        result = ad.merge_share_csv(text, "x.csv")

        self.assertNotIn("B.pdf", result["payload"]["links"])
        self.assertEqual(result["skipped"], 1)
        self.assertEqual(result["problems"][0]["row"], 2)
        self.assertIn("链接", result["problems"][0]["reason"])

    def test_merges_with_existing_links_and_overwrites_same_name(self) -> None:
        payload = {
            "enabled": True,
            "messageTemplate": "hi {title} {url}",
            "links": {
                "2010_图说十二月花神.pdf": {
                    "title": "图说十二月花神",
                    "url": "https://pan.quark.cn/s/old",
                    "code": "",
                },
                "keep.pdf": {"title": "留着", "url": "https://pan.quark.cn/s/keep", "code": "zz"},
            },
        }
        text = _csv(
            _row("2010_图说十二月花神.pdf", "https://pan.quark.cn/s/new"),
            _row("新增.pdf", "https://pan.quark.cn/s/added"),
        )
        result = ad.merge_share_csv(text, "x.csv", payload)
        links = result["payload"]["links"]

        self.assertEqual(links["2010_图说十二月花神.pdf"]["url"], "https://pan.quark.cn/s/new")
        self.assertEqual(links["keep.pdf"]["url"], "https://pan.quark.cn/s/keep")
        self.assertIn("新增.pdf", links)
        self.assertEqual((result["added"], result["updated"]), (1, 1))
        self.assertEqual(result["linkCount"], 3)
        self.assertTrue(result["payload"]["enabled"])
        self.assertEqual(result["payload"]["messageTemplate"], "hi {title} {url}")

    def test_keeps_existing_code_when_new_row_has_empty_code(self) -> None:
        payload = {"links": {"A.pdf": {"title": "A", "url": "https://pan.quark.cn/s/old", "code": "ab12"}}}
        result = ad.merge_share_csv(_csv(_row("A.pdf", "https://pan.quark.cn/s/new")), "x.csv", payload)

        entry = result["payload"]["links"]["A.pdf"]
        self.assertEqual(entry["url"], "https://pan.quark.cn/s/new")
        self.assertEqual(entry["code"], "ab12")

    def test_reimport_same_csv_is_idempotent(self) -> None:
        text = _csv(_row("A.pdf", "https://pan.quark.cn/s/aaa"))
        first = ad.merge_share_csv(text, "x.csv")
        second = ad.merge_share_csv(text, "x.csv", first["payload"])

        self.assertEqual((first["added"], first["updated"]), (1, 0))
        self.assertEqual((second["added"], second["updated"]), (0, 1))
        self.assertEqual(second["linkCount"], 1)

    def test_ignores_blank_rows(self) -> None:
        text = _csv(_row("A.pdf", "https://pan.quark.cn/s/aaa"), ",,,,")
        result = ad.merge_share_csv(text, "x.csv")

        self.assertEqual(result["added"], 1)
        self.assertEqual(result["skipped"], 0)
        self.assertEqual(result["total"], 1)


class ImportCsvTextTest(unittest.TestCase):
    """落盘 + 服务内存刷新：用临时 delivery_links.json，不碰 data/。"""

    def setUp(self) -> None:
        if ad is None:
            self.skipTest(f"auto_delivery 不可导入：{IMPORT_ERROR}")
        import json
        import tempfile
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.links_path = os.path.join(self.tempdir.name, "delivery_links.json")
        with open(self.links_path, "w", encoding="utf-8") as fh:
            json.dump({"enabled": True, "links": {}, "items": {}}, fh)
        patcher = patch.object(ad, "LINKS_PATH", self.links_path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _written(self) -> dict:
        import json
        with open(self.links_path, encoding="utf-8") as fh:
            return json.load(fh)

    def test_import_csv_text_writes_merged_links(self) -> None:
        text = _csv(_row("A.pdf", "https://pan.quark.cn/s/aaa"))
        stats = ad.import_csv_text("batch.csv", text)

        self.assertEqual((stats["added"], stats["updated"]), (1, 0))
        self.assertEqual(stats["linkCount"], 1)
        written = self._written()
        self.assertEqual(written["links"]["A.pdf"]["url"], "https://pan.quark.cn/s/aaa")
        self.assertEqual(written["source"], "batch.csv")

    def test_rejects_csv_with_no_recognizable_rows(self) -> None:
        import serve_workbench as wb
        before = self._written()

        with self.assertRaises(wb.ApiError):
            ad.import_csv_text("bad.csv", "\ufeff创建分享状态,乱七八糟\n")

        self.assertEqual(self._written(), before)

    def test_rejects_csv_where_every_row_fails(self) -> None:
        import serve_workbench as wb
        before = self._written()

        with self.assertRaises(wb.ApiError):
            ad.import_csv_text("bad.csv", _csv(_row("B.pdf", "")))

        self.assertEqual(self._written(), before)

    def test_service_import_updates_in_memory_links(self) -> None:
        service = ad.DeliveryService(client=None)
        self.assertEqual(service.snapshot()["linkCount"], 0)

        stats = service.import_csv("batch.csv", _csv(_row("A.pdf", "https://pan.quark.cn/s/aaa")))

        self.assertEqual(stats["added"], 1)
        self.assertEqual(service.snapshot()["linkCount"], 1)
        self.assertEqual(service._resolve("110", "A PDF电子版")["url"], "https://pan.quark.cn/s/aaa")


if __name__ == "__main__":
    unittest.main()
