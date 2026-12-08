"""`scripts/collect_user_items.py` 与真实 `ItemApi` 的集成测试（离线）。

不联网：把 `client.post_json` 替换成按请求体返回预置响应的假实现，
用来验证我们传给 `ItemApi.get_user_items()` 的参数名、data 结构与分页语义
与真实代码一致。

本机未安装 pyxianyu 依赖时自动 SKIP；CI（`pip install -r requirements.txt`）会执行。
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for path in (SCRIPTS,):
    if path not in sys.path:
        sys.path.insert(0, path)

import collect_user_items as cui  # noqa: E402

try:
    from pyxianyu.xianyu_apis import XianyuApis

    _HAS_PYXIANYU = True
except Exception:  # noqa: BLE001 - 依赖缺失（blackboxprotobuf / loguru 等）时跳过
    _HAS_PYXIANYU = False


class _FakeResponse:
    def __init__(self, payload, url):
        self._payload = payload
        self.url = url
        self.status_code = 200
        self.cookies = {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        return None


def _card(item_id, title, price="10"):
    return {
        "cardType": 1003,
        "cardData": {
            "id": item_id,
            "title": title,
            "itemStatus": 0,
            "priceInfo": {"preText": "¥", "price": price},
            "picInfo": {"picUrl": "http://img.alicdn.com/{0}.jpg".format(item_id)},
            "detailParams": {"itemId": item_id, "title": title, "soldPrice": price},
        },
    }


def _groups():
    return [
        {"groupId": 1, "groupName": "综合", "itemNumber": 3, "groupType": 0, "defaultGroup": True},
        {"groupId": 2, "groupName": "在售", "itemNumber": 2, "groupType": 0, "defaultGroup": True},
    ]


@unittest.skipUnless(_HAS_PYXIANYU, "pyxianyu 依赖未安装，跳过集成测试")
class RealItemApiIntegrationTest(unittest.TestCase):
    def _make_api(self, handler):
        api = XianyuApis({"unb": "2206538887867", "_m_h5_tk": "tk_1700000000000"}, "dev-id")
        calls = []

        def fake_post_json(url, params, data_val, headers=None, verify=None):
            data = json.loads(data_val)
            calls.append({"url": url, "params": dict(params), "data": data})
            return _FakeResponse(handler(data), url)

        api.client.post_json = fake_post_json
        return api, calls

    def test_probe_builds_expected_request(self):
        def handler(data):
            return {
                "ret": ["SUCCESS::调用成功"],
                "data": {
                    "cardList": [_card("814648814870", "Python远程安装")],
                    "itemGroupList": _groups(),
                    "totalCount": 1,
                    "nextPage": False,
                },
            }

        api, calls = self._make_api(handler)
        result = cui.probe(api, user_id="2221158866011")

        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0]["url"].endswith("/h5/mtop.idle.web.xyh.item.list/1.0/"))
        self.assertEqual(calls[0]["params"]["api"], "mtop.idle.web.xyh.item.list")
        self.assertEqual(
            calls[0]["data"],
            {"pageNumber": 1, "userId": "2221158866011", "pageSize": 20, "needGroupInfo": True},
        )
        self.assertEqual(result["totalCount"], 1)
        self.assertEqual(result["cardCount"], 1)
        self.assertEqual([g["groupName"] for g in result["groups"]], ["综合", "在售"])

    def test_collect_paginates_and_switches_group(self):
        def handler(data):
            if data.get("needGroupInfo"):
                return {
                    "ret": ["SUCCESS::调用成功"],
                    "data": {
                        "cardList": [_card("A", "甲"), _card("B", "乙")],
                        "itemGroupList": _groups(),
                        "totalCount": 3,
                        "nextPage": True,
                        "nextPageModel": "cursor-2",
                        "nextPageNum": 2,
                    },
                }
            if data.get("groupName") == "在售":
                return {
                    "ret": ["SUCCESS::调用成功"],
                    "data": {"cardList": [_card("A", "甲", price="12")], "nextPage": False},
                }
            if data.get("nextPageModel") == "cursor-2":
                return {
                    "ret": ["SUCCESS::调用成功"],
                    "data": {"cardList": [_card("C", "丙")], "nextPage": False},
                }
            raise AssertionError("unexpected request: {0}".format(data))

        api, calls = self._make_api(handler)
        result = cui.collect(api, user_id="2221158866011", group_mode="all", delay=0, jitter=0,
                             sleep=lambda _s: None)

        self.assertEqual([r["item_id"] for r in result.items], ["A", "B", "C"])
        self.assertEqual(result.requests, 3)
        self.assertFalse(result.truncated)

        # 第 1 页：带 needGroupInfo 且不带分组参数
        self.assertTrue(calls[0]["data"]["needGroupInfo"])
        self.assertNotIn("groupName", calls[0]["data"])
        # 第 2 页：带分组参数与游标
        self.assertEqual(calls[1]["data"]["groupName"], "综合")
        self.assertEqual(calls[1]["data"]["nextPageModel"], "cursor-2")
        self.assertEqual(calls[1]["data"]["nextPageNum"], 2)
        self.assertNotIn("needGroupInfo", calls[1]["data"])
        # 第 3 次：切换到第二个分组，从头开始
        self.assertEqual(calls[2]["data"]["groupName"], "在售")
        self.assertEqual(calls[2]["data"]["pageNumber"], 1)
        self.assertNotIn("nextPageModel", calls[2]["data"])

        rows = {r["item_id"]: r for r in result.items}
        self.assertEqual(rows["A"]["groups"], ["综合", "在售"])

    def test_token_expired_from_real_exception_type(self):
        def handler(data):
            return {"ret": ["FAIL_SYS_SESSION_EXPIRED::Session过期"], "data": {}}

        api, _calls = self._make_api(handler)
        with self.assertRaises(cui.TokenExpiredError):
            cui.collect(api, user_id="2221158866011", delay=0, jitter=0, retries=0,
                        sleep=lambda _s: None)

    def test_anonymous_placeholder_token_can_sign(self):
        """匿名模式：没有 Cookie 也能用占位 _m_h5_tk 让 build_signed_form 算出 sign。"""
        cookie_str, injected = cui.ensure_bootstrap_token("")
        self.assertTrue(injected)
        api = XianyuApis(cui.parse_cookie_pairs(cookie_str), "dev-id")
        captured = {}

        def fake_session_post(url, params=None, headers=None, data=None, verify=None, **kwargs):
            captured["params"] = dict(params or {})
            captured["data"] = data
            return _FakeResponse(
                {"ret": ["SUCCESS::调用成功"],
                 "data": {"cardList": [_card("A", "甲")], "itemGroupList": _groups(),
                          "totalCount": 1, "nextPage": False}},
                url,
            )

        api.client.session.post = fake_session_post
        result = cui.probe(api, user_id="2221158866011")
        self.assertEqual(result["cardCount"], 1)
        self.assertEqual(len(captured["params"].get("sign", "")), 32)
        self.assertEqual(captured["params"].get("api"), "mtop.idle.web.xyh.item.list")

    def test_collect_retries_after_token_empty(self):
        state = {"n": 0}

        def handler(data):
            state["n"] += 1
            if state["n"] == 1:
                return {"ret": ["FAIL_SYS_TOKEN_EMPTY::令牌为空"], "data": {}}
            return {
                "ret": ["SUCCESS::调用成功"],
                "data": {"cardList": [_card("A", "甲")], "itemGroupList": _groups(),
                         "nextPage": False},
            }

        api, calls = self._make_api(handler)
        result = cui.collect(api, user_id="2221158866011", delay=0, jitter=0,
                             sleep=lambda _s: None)
        self.assertEqual([r["item_id"] for r in result.items], ["A"])
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
