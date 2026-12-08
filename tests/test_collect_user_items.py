"""`scripts/collect_user_items.py` 的离线单测。

本文件刻意不 import `pyxianyu`（第三方依赖可能未装），只测纯函数、
分页/重试/去重/落盘逻辑，全部通过依赖注入的 FakeApi 驱动。
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for path in (ROOT, SCRIPTS):
    if path not in sys.path:
        sys.path.insert(0, path)

import collect_user_items as cui  # noqa: E402


def _page(cards, *, next_page=False, next_page_model=None, next_page_num=None,
          groups=None, total_count=None):
    data = {
        "cardList": cards,
        "nextPage": next_page,
        "nextPageNum": next_page_num,
        "nextPageModel": next_page_model,
        "itemGroupList": groups or [],
    }
    if total_count is not None:
        data["totalCount"] = total_count
    return {"ret": ["SUCCESS::调用成功"], "data": data}


def _card(item_id, title=None, price="10", status=0):
    return {
        "cardType": 1003,
        "cardData": {
            "id": item_id,
            "title": title or f"商品-{item_id}",
            "itemStatus": status,
            "priceInfo": {"preText": "¥", "price": price},
            "picInfo": {"picUrl": f"http://img.alicdn.com/{item_id}.jpg"},
            "detailParams": {
                "itemId": item_id,
                "title": title or f"商品-{item_id}",
                "soldPrice": price,
                "categoryId": 50023914,
            },
        },
    }


class FakeApi:
    """按 (groupName, pageNumber) 返回预置响应，并记录每次调用。"""

    def __init__(self, pages, *, fail_times=0, fail_exc=None, fail_on_calls=None):
        self.pages = pages
        self.calls = []
        self.fail_times = fail_times
        self.fail_exc = fail_exc
        self.fail_on_calls = set(fail_on_calls or ())
        self.call_count = 0

    def get_user_items(self, user_id, **kwargs):
        self.calls.append(dict(kwargs))
        self.call_count += 1
        if self.call_count in self.fail_on_calls:
            raise self.fail_exc or RuntimeError("scripted failure")
        if self.fail_times > 0:
            self.fail_times -= 1
            raise self.fail_exc or RuntimeError("transient")
        key = (kwargs.get("group_name"), kwargs.get("page_number", 1))
        if key not in self.pages:
            raise AssertionError(f"unexpected call: {key}")
        return self.pages[key]


def _groups():
    return [
        {"groupId": 1, "groupName": "综合", "itemNumber": 3, "groupType": 0, "defaultGroup": True},
        {"groupId": 2, "groupName": "在售", "itemNumber": 2, "groupType": 0, "defaultGroup": True},
        {"groupId": 3, "groupName": "已售出", "itemNumber": 1, "groupType": 1, "defaultGroup": True},
    ]


class ParseUserIdTest(unittest.TestCase):
    def test_bare_digits(self):
        self.assertEqual(cui.parse_user_id("2221158866011"), "2221158866011")

    def test_full_url_with_extra_params(self):
        url = (
            "https://www.goofish.com/personal?spm=a21ybx.item.itemHeader.1.7a1d73620bY41p"
            "&userId=2221158866011"
        )
        self.assertEqual(cui.parse_user_id(url), "2221158866011")

    def test_url_without_scheme(self):
        self.assertEqual(
            cui.parse_user_id("www.goofish.com/personal?userId=2221158866011"), "2221158866011"
        )

    def test_missing_user_id(self):
        self.assertIsNone(cui.parse_user_id("https://www.goofish.com/personal?spm=x"))
        self.assertIsNone(cui.parse_user_id("https://www.goofish.com/personal?userId="))
        self.assertIsNone(cui.parse_user_id(""))


class ResolveCookieTest(unittest.TestCase):
    def test_env_cookie_wins(self):
        env = {"XIANYU_COOKIE": "a=1; _m_h5_tk=tk", "XY_COOKIE_STR": "b=2"}
        self.assertEqual(cui.resolve_cookie(env, ROOT), "a=1; _m_h5_tk=tk")

    def test_smoke_env_fallback(self):
        env = {"XY_COOKIE_STR": "unb=9; _m_h5_tk=tk_1"}
        self.assertEqual(cui.resolve_cookie(env, ROOT), "unb=9; _m_h5_tk=tk_1")

    def test_cookie_file_relative_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "cookie.txt"), "w", encoding="utf-8") as fh:
                fh.write("unb=1; _m_h5_tk=tk\n")
            env = {"XIANYU_COOKIE_FILE": "cookie.txt"}
            self.assertEqual(cui.resolve_cookie(env, tmp), "unb=1; _m_h5_tk=tk")

    def test_missing_returns_empty_for_anonymous_mode(self):
        self.assertEqual(cui.resolve_cookie({}, ROOT), "")

    def test_read_failure_raises_cookie_error(self):
        env = {"XIANYU_COOKIE_FILE": "not-exists.txt"}
        with self.assertRaises(cui.CookieError):
            cui.resolve_cookie(env, ROOT)


class FlattenCardTest(unittest.TestCase):
    def test_extracts_known_fields(self):
        row = cui.flatten_card(_card("814648814870", title="Python远程安装", price="10"))
        self.assertEqual(row["item_id"], "814648814870")
        self.assertEqual(row["title"], "Python远程安装")
        self.assertEqual(row["price"], "10")
        self.assertEqual(row["price_text"], "¥10")
        self.assertEqual(row["item_status"], 0)
        self.assertEqual(row["category_id"], 50023914)
        self.assertEqual(row["card_type"], 1003)
        self.assertIn("814648814870", row["pic_url"])

    def test_tolerates_unknown_shape(self):
        row = cui.flatten_card({"cardType": 1003})
        self.assertEqual(row["item_id"], "")
        self.assertEqual(row["title"], "")
        self.assertEqual(row["price"], "")
        self.assertEqual(row["pic_url"], "")

    def test_prefers_detail_item_id(self):
        card = _card("first")
        card["cardData"]["detailParams"]["itemId"] = "second"
        self.assertEqual(cui.flatten_card(card)["item_id"], "second")

    def test_builds_web_url(self):
        row = cui.flatten_card(_card("814648814870"))
        self.assertEqual(row["item_url"], "https://www.goofish.com/item?id=814648814870")

    def test_cleans_zero_width_title(self):
        card = {"cardType": 1003, "cardData": {"id": "123", "title": "\u200b", "categoryId": 99}}
        row = cui.flatten_card(card)
        self.assertEqual(row["title"], "")  # 平台返回的零宽字符要清掉
        self.assertEqual(row["category_id"], 99)  # categoryId 在 cardData 层级

    def test_category_id_falls_back_to_card_data(self):
        card = _card("123")
        card["cardData"]["categoryId"] = 50023914
        del card["cardData"]["detailParams"]["categoryId"]
        self.assertEqual(cui.flatten_card(card)["category_id"], 50023914)


class ExtractGroupsTest(unittest.TestCase):
    def test_returns_group_list(self):
        groups = cui.extract_groups({"itemGroupList": _groups()})
        self.assertEqual([g["groupName"] for g in groups], ["综合", "在售", "已售出"])

    def test_missing_returns_empty(self):
        self.assertEqual(cui.extract_groups({}), [])
        self.assertEqual(cui.extract_groups({"itemGroupList": None}), [])


class CollectTest(unittest.TestCase):
    def _pages(self):
        return {
            (None, 1): _page([_card("A"), _card("B")], next_page=True, next_page_model="m2",
                             next_page_num=2, groups=_groups(), total_count=3),
            ("综合", 2): _page([_card("C")]),
            ("在售", 1): _page([_card("A", price="12")]),
            ("已售出", 1): _page([_card("C", status=1)]),
        }

    def test_paginates_all_groups_and_dedupes(self):
        api = FakeApi(self._pages())
        result = cui.collect(api, user_id="u1", group_mode="all", delay=0, jitter=0,
                             sleep=lambda s: None)

        self.assertEqual(len(api.calls), 4)
        self.assertEqual([c["page_number"] for c in api.calls], [1, 2, 1, 1])
        self.assertEqual(api.calls[0]["need_group_info"], True)
        self.assertEqual(api.calls[0]["group_name"], None)
        self.assertEqual(api.calls[1]["group_name"], "综合")
        self.assertEqual(api.calls[1]["next_page_model"], "m2")
        self.assertEqual(api.calls[1]["next_page_num"], 2)
        self.assertEqual(api.calls[2]["group_name"], "在售")
        self.assertFalse(api.calls[2]["need_group_info"])

        ids = [r["item_id"] for r in result.items]
        self.assertEqual(ids, ["A", "B", "C"])

        rows = {r["item_id"]: r for r in result.items}
        self.assertEqual(rows["A"]["groups"], ["综合", "在售"])
        self.assertEqual(rows["C"]["groups"], ["综合", "已售出"])
        self.assertEqual(result.requests, 4)
        self.assertFalse(result.truncated)
        self.assertEqual(result.user_id, "u1")

    def test_default_mode_stops_after_first_group(self):
        api = FakeApi(self._pages())
        result = cui.collect(api, user_id="u1", group_mode="default", delay=0, jitter=0,
                             sleep=lambda s: None)
        self.assertEqual(len(api.calls), 2)
        self.assertEqual([r["item_id"] for r in result.items], ["A", "B", "C"])

    def test_respects_max_pages(self):
        pages = {
            (None, 1): _page([_card("A")], next_page=True, groups=_groups()),
            ("综合", 2): _page([_card("B")], next_page=True, next_page_model="m3"),
        }
        api = FakeApi(pages)
        result = cui.collect(api, user_id="u1", max_pages=2, delay=0, jitter=0,
                             group_mode="default", sleep=lambda s: None)
        self.assertEqual(len(api.calls), 2)
        self.assertTrue(result.truncated)

    def test_stops_on_max_requests(self):
        api = FakeApi(self._pages())
        result = cui.collect(api, user_id="u1", max_requests=1, delay=0, jitter=0,
                             sleep=lambda s: None)
        self.assertEqual(result.requests, 1)
        self.assertTrue(result.truncated)
        self.assertEqual([r["item_id"] for r in result.items], ["A", "B"])

    def test_sleeps_between_requests_only(self):
        sleeps = []
        api = FakeApi(self._pages())
        cui.collect(api, user_id="u1", delay=0.5, jitter=0, sleep=sleeps.append)
        self.assertEqual(sleeps, [0.5] * (len(api.calls) - 1))

    def test_retries_transient_error(self):
        api = FakeApi(self._pages(), fail_times=1)
        result = cui.collect(api, user_id="u1", delay=0, jitter=0, retries=1,
                             sleep=lambda s: None)
        self.assertEqual(result.requests, 3)  # 2 次成功（默认只扫首分组）+ 1 次失败
        self.assertEqual([r["item_id"] for r in result.items], ["A", "B", "C"])

    def test_raises_after_exhausting_retries(self):
        api = FakeApi(self._pages(), fail_times=9)
        with self.assertRaises(cui.CollectError):
            cui.collect(api, user_id="u1", delay=0, jitter=0, retries=1, sleep=lambda s: None)

    def test_token_expired_raises_immediately(self):
        exc = RuntimeError("boom")
        exc.ret = ["FAIL_SYS_SESSION_EXPIRED::Session过期"]
        api = FakeApi(self._pages(), fail_times=1, fail_exc=exc)
        with self.assertRaises(cui.TokenExpiredError):
            cui.collect(api, user_id="u1", delay=0, jitter=0, retries=3, sleep=lambda s: None)
        self.assertEqual(len(api.calls), 1)

    def test_missing_mtop_token_raises_cookie_error(self):
        api = FakeApi(self._pages(), fail_times=9,
                      fail_exc=RuntimeError("缺少 _m_h5_tk cookie，无法生成签名"))
        with self.assertRaises(cui.CookieError):
            cui.collect(api, user_id="u1", delay=0, jitter=0, retries=3,
                        sleep=lambda _s: None)

    def test_token_bootstrap_retries_then_succeeds(self):
        exc = RuntimeError("闲鱼接口返回失败")
        exc.ret = ["FAIL_SYS_TOKEN_EMPTY::令牌为空"]
        api = FakeApi(self._pages(), fail_times=1, fail_exc=exc)
        result = cui.collect(api, user_id="u1", delay=0, jitter=0, retries=3,
                             sleep=lambda _s: None)
        self.assertEqual([r["item_id"] for r in result.items], ["A", "B", "C"])
        self.assertEqual(result.requests, 3)  # 1 次 token 引导 + 2 次成功（默认只扫首分组）
        self.assertEqual(len(api.calls), 3)

    def test_token_bootstrap_exhausted_raises_collect_error(self):
        exc = RuntimeError("闲鱼接口返回失败")
        exc.ret = ["FAIL_SYS_TOKEN_EMPTY::令牌为空"]
        api = FakeApi(self._pages(), fail_times=9, fail_exc=exc)
        with self.assertRaises(cui.CollectError) as ctx:
            cui.collect(api, user_id="u1", delay=0, jitter=0, retries=1,
                        sleep=lambda _s: None)
        self.assertNotIsInstance(ctx.exception, cui.TokenExpiredError)

    def test_view_limit_mid_run_keeps_partial_result(self):
        exc = RuntimeError("闲鱼接口返回失败")
        exc.ret = ["FAIL_BIZ_FORBIDDEN::||最大可查看页数或者每页最大可查看商品数超限"]
        api = FakeApi(self._pages(), fail_on_calls={2}, fail_exc=exc)
        result = cui.collect(api, user_id="u1", delay=0, jitter=0, retries=3,
                             sleep=lambda _s: None)
        self.assertEqual([r["item_id"] for r in result.items], ["A", "B"])
        self.assertTrue(result.truncated)
        self.assertTrue(result.view_limit)
        summary = cui.summarize(result)
        self.assertTrue(any("查看上限" in w for w in summary["warnings"]))

    def test_view_limit_on_first_page_raises(self):
        exc = RuntimeError("闲鱼接口返回失败")
        exc.ret = ["FAIL_BIZ_FORBIDDEN::||最大可查看页数或者每页最大可查看商品数超限"]
        api = FakeApi(self._pages(), fail_on_calls={1}, fail_exc=exc)
        with self.assertRaises(cui.ViewLimitError):
            cui.collect(api, user_id="u1", delay=0, jitter=0, sleep=lambda _s: None)

    def test_skips_cards_without_item_id(self):
        pages = {(None, 1): _page([_card("A"), {"cardType": 1003, "cardData": {}}], groups=_groups())}
        api = FakeApi(pages)
        result = cui.collect(api, user_id="u1", delay=0, jitter=0, group_mode="default",
                             sleep=lambda s: None)
        self.assertEqual([r["item_id"] for r in result.items], ["A"])
        self.assertEqual(result.skipped_cards, 1)


class TokenExpiredTest(unittest.TestCase):
    def test_markers(self):
        for marker in ("TOKEN_EXOIRED", "TOKEN_EXPIRED", "FAIL_SYS_SESSION_EXPIRED",
                       "令牌过期", "Session 过期"):
            exc = RuntimeError("调用失败")
            exc.ret = [f"FAIL_BIZ::{marker}"]
            self.assertTrue(cui.is_token_expired(exc), marker)

    def test_normal_error_not_token_expired(self):
        exc = RuntimeError("timeout")
        exc.ret = ["FAIL_BIZ::SYSTEM_ERROR"]
        self.assertFalse(cui.is_token_expired(exc))

    def test_token_empty_is_bootstrap_not_expired(self):
        exc = RuntimeError("闲鱼接口返回失败")
        exc.ret = ["FAIL_SYS_TOKEN_EMPTY::令牌为空"]
        self.assertTrue(cui.is_token_bootstrap(exc))
        self.assertFalse(cui.is_token_expired(exc))

    def test_view_limit_markers(self):
        exc = RuntimeError("闲鱼接口返回失败")
        exc.ret = ["FAIL_BIZ_FORBIDDEN::||最大可查看页数或者每页最大可查看商品数超限"]
        self.assertTrue(cui.is_view_limit(exc))
        self.assertFalse(cui.is_token_expired(exc))


class ProbeTest(unittest.TestCase):
    def test_probe_returns_groups_and_sample(self):
        pages = {(None, 1): _page([_card("A")], groups=_groups(), total_count=3)}
        api = FakeApi(pages)
        probe = cui.probe(api, user_id="u1", sleep=lambda s: None)
        self.assertEqual(probe["totalCount"], 3)
        self.assertEqual([g["groupName"] for g in probe["groups"]], ["综合", "在售", "已售出"])
        self.assertEqual(probe["cardCount"], 1)
        self.assertEqual(api.calls[0]["need_group_info"], True)

    def test_probe_handles_token_bootstrap(self):
        exc = RuntimeError("闲鱼接口返回失败")
        exc.ret = ["FAIL_SYS_TOKEN_EMPTY::令牌为空"]
        pages = {(None, 1): _page([_card("A")], groups=_groups(), total_count=1)}
        api = FakeApi(pages, fail_times=1, fail_exc=exc)
        result = cui.probe(api, user_id="u1", sleep=lambda s: None)
        self.assertEqual(result["cardCount"], 1)
        self.assertEqual(len(api.calls), 2)  # 1 次引导 + 1 次成功

    def test_probe_view_limit_raises(self):
        exc = RuntimeError("闲鱼接口返回失败")
        exc.ret = ["FAIL_BIZ_FORBIDDEN::||最大可查看页数或者每页最大可查看商品数超限"]
        api = FakeApi({}, fail_on_calls={1}, fail_exc=exc)
        with self.assertRaises(cui.ViewLimitError):
            cui.probe(api, user_id="u1", retries=2, sleep=lambda s: None)


class OutputTest(unittest.TestCase):
    def test_write_csv_has_bom_and_header(self):
        rows = [{"item_id": "A", "title": "标题", "price": "10", "price_text": "¥10",
                 "sold_price": "10", "item_status": 0, "groups": ["综合", "在售"],
                 "category_id": 1, "pic_url": "http://x", "card_type": 1003,
                 "collected_at": "2026-01-01T00:00:00"}]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "out.csv")
            cui.write_csv(path, rows)
            with open(path, "rb") as fh:
                raw = fh.read()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
            text = raw.decode("utf-8-sig")
            lines = text.splitlines()
            self.assertEqual(lines[0].split(","), list(cui.CSV_COLUMNS))
            self.assertEqual(len(lines), 2)
            self.assertIn("综合|在售", lines[1])

    def test_write_csv_quotes_commas(self):
        rows = [{"item_id": "A", "title": "有,逗号", "price": "1", "price_text": "¥1",
                 "sold_price": "1", "item_status": 0, "groups": [],
                 "category_id": 1, "pic_url": "", "card_type": 1,
                 "collected_at": "t"}]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "out.csv")
            cui.write_csv(path, rows)
            with open(path, encoding="utf-8-sig") as fh:
                lines = fh.read().splitlines()
            self.assertIn('"有,逗号"', lines[1])

    def test_write_json_roundtrip(self):
        payload = {"userId": "u1", "items": [{"item_id": "A"}]}
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "out.json")
            cui.write_json(path, payload)
            with open(path, encoding="utf-8") as fh:
                self.assertEqual(json.load(fh), payload)

    def test_build_output_paths_uses_timestamp(self):
        paths = cui.build_output_paths("data", "2221158866011", stamp="20260101_120000")
        self.assertTrue(paths["json"].endswith(os.path.join("data", "user_items_2221158866011_20260101_120000.json")))
        self.assertTrue(paths["csv"].endswith(".csv"))

    def test_summarize_warns_on_count_mismatch(self):
        result = cui.CollectResult(
            user_id="u1", collected_at="t", group_mode="all",
            groups=_groups(),
            group_stats=[
                {"name": "综合", "itemNumber": 3, "scanned": 3, "pages": 2},
                {"name": "在售", "itemNumber": 2, "scanned": 2, "pages": 1},
                {"name": "已售出", "itemNumber": 1, "scanned": 0, "pages": 1},
            ],
            items=[{"item_id": "A"}, {"item_id": "B"}, {"item_id": "C"}],
            requests=4, truncated=False, skipped_cards=0,
        )
        summary = cui.summarize(result)
        self.assertEqual(summary["unique"], 3)
        self.assertTrue(any("已售出" in w for w in summary["warnings"]))


class CookieValidationTest(unittest.TestCase):
    def test_complete_cookie_passes(self):
        cookie = "unb=2206538887867; _m_h5_tk=abc_1700000000000; cookie2=deadbeef"
        self.assertEqual(cui.validate_cookie(cookie), [])

    def test_no_cookie_means_anonymous(self):
        warnings = cui.validate_cookie("")
        self.assertEqual(len(warnings), 1)
        self.assertIn("匿名", warnings[0])

    def test_unparseable_cookie_falls_back_to_anonymous(self):
        warnings = cui.validate_cookie("cookie2\n21a7bcc4b02fe741ee8c4bb9e6acef4d")
        self.assertTrue(any("无法解析" in w for w in warnings))
        self.assertTrue(any("匿名" in w for w in warnings))

    def test_partial_cookie_lists_missing_keys(self):
        warnings = cui.validate_cookie("cookie2=21a7bcc4b02fe741ee8c4bb9e6acef4d")
        self.assertTrue(any("_m_h5_tk" in w for w in warnings))
        self.assertTrue(any("unb" in w for w in warnings))

    def test_ensure_bootstrap_token_injects_placeholder(self):
        cookie_str, injected = cui.ensure_bootstrap_token("cookie2=21a7bcc4b02fe741ee8c4bb9e6acef4d")
        self.assertTrue(injected)
        self.assertEqual(cui.parse_cookie_pairs(cookie_str)["_m_h5_tk"], cui.BOOTSTRAP_TOKEN)

    def test_ensure_bootstrap_token_keeps_existing_token(self):
        cookie_str, injected = cui.ensure_bootstrap_token("_m_h5_tk=real_1; unb=1")
        self.assertFalse(injected)
        self.assertEqual(cui.parse_cookie_pairs(cookie_str)["_m_h5_tk"], "real_1")

    def test_ensure_bootstrap_token_on_empty_cookie(self):
        cookie_str, injected = cui.ensure_bootstrap_token("")
        self.assertTrue(injected)
        self.assertEqual(cui.parse_cookie_pairs(cookie_str), {"_m_h5_tk": cui.BOOTSTRAP_TOKEN})

    def test_normalize_cookie_str(self):
        self.assertEqual(cui.normalize_cookie_str("a=1;b=2; _m_h5_tk=t"),
                         "a=1; b=2; _m_h5_tk=t")

    def test_parse_cookie_pairs(self):
        self.assertEqual(
            cui.parse_cookie_pairs("unb=1; _m_h5_tk=tk_; cookie2=c2"),
            {"unb": "1", "_m_h5_tk": "tk_", "cookie2": "c2"},
        )
        self.assertEqual(cui.parse_cookie_pairs("no-equals-here"), {})

    def test_is_missing_mtop_token(self):
        self.assertTrue(cui.is_missing_mtop_token(RuntimeError("缺少 _m_h5_tk cookie，无法生成签名")))
        self.assertFalse(cui.is_missing_mtop_token(RuntimeError("timeout")))


class MainCliTest(unittest.TestCase):
    """用 patched 依赖验证 CLI 主流程（不联网、不 import pyxianyu）。"""

    def _pages(self):
        return {
            (None, 1): _page([_card("A"), _card("B")], next_page=True, next_page_model="m2",
                             next_page_num=2, groups=_groups(), total_count=3),
            ("综合", 2): _page([_card("C")]),
            ("在售", 1): _page([_card("A", price="12")]),
            ("已售出", 1): _page([_card("C", status=1)]),
        }

    def _fake_loader(self, api):
        return lambda: (lambda s: {"unb": "1", "_m_h5_tk": "tk"},
                        lambda uid: "dev-" + uid,
                        lambda cookies, device_id: api)

    def _capturing_loader(self, api, captured):
        def loader():
            return (
                cui.parse_cookie_pairs,
                lambda uid: "dev-" + uid,
                lambda cookies, device_id: captured.append(dict(cookies)) or api,
            )

        return loader

    def test_anonymous_mode_probe_returns_0(self):
        api = FakeApi(self._pages())
        captured = []
        env = {k: "" for k in ("XIANYU_COOKIE", "XIANYU_COOKIE_FILE", "XY_COOKIE_STR")}
        out, err = io.StringIO(), io.StringIO()
        with patch.object(cui, "_load_pyxianyu", self._capturing_loader(api, captured)), \
                patch.dict(os.environ, env, clear=False), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            exit_code = cui.main(["--user-id", "2221158866011", "--probe"])
        self.assertEqual(exit_code, 0)
        self.assertEqual(captured[0]["_m_h5_tk"], cui.BOOTSTRAP_TOKEN)
        self.assertIn("匿名", err.getvalue())

    def test_partial_cookie_uses_bootstrap_token(self):
        api = FakeApi(self._pages())
        captured = []
        with patch.object(cui, "_load_pyxianyu", self._capturing_loader(api, captured)), \
                patch.dict(os.environ, {"XIANYU_COOKIE": "cookie2=21a7bcc4b02fe741ee8c4bb9e6acef4d"}), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            exit_code = cui.main(["--user-id", "2221158866011", "--probe"])
        self.assertEqual(exit_code, 0)
        self.assertEqual(captured[0]["_m_h5_tk"], cui.BOOTSTRAP_TOKEN)
        self.assertEqual(captured[0]["cookie2"], "21a7bcc4b02fe741ee8c4bb9e6acef4d")

    def test_unparseable_url_returns_3(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(cui.main(["--url", "https://www.goofish.com/personal?spm=x"]), 3)
        self.assertIn("userId", err.getvalue())

    def test_probe_mode_returns_0_without_files(self):
        api = FakeApi(self._pages())
        out = io.StringIO()
        with patch.object(cui, "_load_pyxianyu", self._fake_loader(api)), \
                patch.dict(os.environ, {"XIANYU_COOKIE": "unb=1; _m_h5_tk=tk"}), \
                contextlib.redirect_stdout(out):
            exit_code = cui.main(["--user-id", "2221158866011", "--probe"])
        self.assertEqual(exit_code, 0)
        self.assertIn("探针结果", out.getvalue())
        self.assertIn("在售", out.getvalue())

    def test_full_run_writes_json_and_csv(self):
        api = FakeApi(self._pages())
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(cui, "_load_pyxianyu", self._fake_loader(api)), \
                    patch.dict(os.environ, {"XIANYU_COOKIE": "unb=1; _m_h5_tk=tk"}), \
                    contextlib.redirect_stdout(out):
                exit_code = cui.main([
                    "--user-id", "2221158866011", "--groups", "all",
                    "--delay", "0", "--jitter", "0", "--out-dir", tmp, "--quiet",
                ])
            self.assertEqual(exit_code, 0)
            files = sorted(os.listdir(tmp))
            self.assertEqual(len(files), 2, files)
            json_path = [f for f in files if f.endswith(".json")][0]
            csv_path = [f for f in files if f.endswith(".csv")][0]
            with open(os.path.join(tmp, json_path), encoding="utf-8") as fh:
                payload = json.load(fh)
            self.assertEqual(payload["userId"], "2221158866011")
            self.assertEqual(payload["api"], "mtop.idle.web.xyh.item.list")
            self.assertEqual(len(payload["items"]), 3)
            self.assertEqual(payload["summary"]["unique"], 3)
            with open(os.path.join(tmp, csv_path), "rb") as fh:
                raw = fh.read()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
            self.assertEqual(len(raw.decode("utf-8-sig").splitlines()), 4)

    def test_missing_pyxianyu_returns_2(self):
        err = io.StringIO()
        out = io.StringIO()
        with patch.object(cui, "_load_pyxianyu",
                          side_effect=ModuleNotFoundError("No module named 'blackboxprotobuf'")), \
                patch.dict(os.environ, {"XIANYU_COOKIE": "unb=1; _m_h5_tk=tk"}), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            exit_code = cui.main(["--user-id", "2221158866011", "--probe"])
        self.assertEqual(exit_code, 2)
        self.assertIn("依赖", err.getvalue())

    def test_token_expired_returns_4(self):
        exc = RuntimeError("boom")
        exc.ret = ["FAIL_SYS_SESSION_EXPIRED::Session过期"]
        api = FakeApi(self._pages(), fail_times=1, fail_exc=exc)
        err = io.StringIO()
        out = io.StringIO()
        with patch.object(cui, "_load_pyxianyu", self._fake_loader(api)), \
                patch.dict(os.environ, {"XIANYU_COOKIE": "unb=1; _m_h5_tk=tk"}), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            exit_code = cui.main(["--user-id", "2221158866011", "--probe", "--retries", "0"])
        self.assertEqual(exit_code, 4)
        self.assertIn("登录态", err.getvalue())


if __name__ == "__main__":
    unittest.main()
