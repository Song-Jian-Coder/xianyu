#!/usr/bin/env python3
"""工作台本地后端：扫码登录 / 主页采集 / 批量发布。

零新增依赖（只用 requests + 标准库），前端通过 Vite 代理 `/api` 访问。

启动：
    py -3.13 scripts/serve_workbench.py --port 5190

接口：
    GET  /api/health            服务状态 + 是否已登录
    POST /api/login/qr          生成登录二维码（返回 codeContent，前端渲染）
    GET  /api/login/status      轮询扫码状态；确认后落盘会话
    POST /api/collect           开始采集某主页全部商品（后台任务）
    GET  /api/collect/status    采集进度 / 结果
    POST /api/publish           发布选中条目（后台任务，默认 6 秒间隔）
    GET  /api/publish/status    发布进度 / 逐条结果 / 汇总

本地资料上架（见 local_library.py）：
    POST /api/local/scan                扫描 PDF 文件夹，生成上架草稿
    POST /api/local/extract             一键提取书目与封面
    GET  /api/local/templates           自己的在售商品（选模板）
    POST /api/local/preflight           发布前预检（只读）
    POST /api/local/publish             批量发布本地资料
    GET  /api/local/publish/status      本地资料发布进度
    GET  /api/local/image?path=…        读取资料库封面图
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote

import requests
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
WEB_DIST = os.path.join(ROOT, "web", "dist")
SESSION_FILE = os.path.join(DATA_DIR, "session.json")

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
)
APP_KEY = "34839810"
MTOP_HEADERS = {
    "accept": "application/json",
    "accept-language": "en,zh-CN;q=0.9,zh;q=0.8",
    "content-type": "application/x-www-form-urlencoded",
    "origin": "https://www.goofish.com",
    "referer": "https://www.goofish.com/",
    "user-agent": UA,
}
PASSPORT_HEADERS = {
    "User-Agent": UA,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en,zh-CN;q=0.9,zh;q=0.8",
}
MTOP_URL = "https://h5api.m.goofish.com/h5/{api}/{version}/"
PASSPORT = "https://passport.goofish.com"

MAX_COLLECT_PAGES = 200
MAX_IMAGES = 9


class ApiError(Exception):
    def __init__(self, api: str, ret: str, payload: dict | None = None):
        super().__init__(f"{api} 失败: {ret}")
        self.api = api
        self.ret = ret
        self.payload = payload or {}


class XianyuClient:
    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": UA})
        self.lock = threading.Lock()
        self._session_ok: bool | None = None
        self._session_checked_at = 0.0
        self.load_session()

    # ---------- 会话 ----------
    def load_session(self) -> None:
        if not os.path.exists(SESSION_FILE):
            return
        try:
            with open(SESSION_FILE, encoding="utf-8") as fh:
                cookies = json.load(fh)
            if isinstance(cookies, dict):
                # 显式带上 domain，避免拿到「空域名」cookie 后与服务端 Set-Cookie
                # 下发的同名 cookie 冲突（requests 的 cookies.get 会直接抛 CookieConflictError）
                for name, value in cookies.items():
                    if name and value:
                        self.session.cookies.set(name, value, domain=".goofish.com", path="/")
        except (OSError, ValueError):
            pass

    def save_session(self) -> None:
        os.makedirs(DATA_DIR, exist_ok=True)
        cookies = {
            cookie.name: cookie.value
            for cookie in self.session.cookies
            if cookie.domain and "goofish.com" in cookie.domain
        }
        with open(SESSION_FILE, "w", encoding="utf-8") as fh:
            json.dump(cookies, fh, ensure_ascii=False, indent=2)

    def cookie_value(self, name: str) -> str:
        """安全读取 cookie：容忍同名 cookie 存在于多个 domain（不做冲突检查）。"""
        values = self.session.cookies.get_dict()
        if values.get(name):
            return values[name]
        for cookie in self.session.cookies:
            if cookie.name == name and cookie.value:
                return cookie.value
        return ""

    def nickname(self) -> str:
        return self.cookie_value("tracknick")

    def unb(self) -> str:
        return self.cookie_value("unb")

    def logged_in(self) -> bool:
        """仅判断是否持有登录 cookie；是否仍然有效请用 session_ok()。"""
        return bool(self.unb())

    def session_ok(self, *, ttl: float = 30.0, force: bool = False) -> bool:
        """真实校验登录态：调用一次需登录的接口，结果缓存 ttl 秒。"""
        if not self.logged_in():
            self._session_ok = False
            return False
        now = time.time()
        if not force and self._session_ok is not None and now - self._session_checked_at < ttl:
            return self._session_ok
        try:
            self.mtop("mtop.idle.web.user.page.nav", {}, log_id="session_check")
            self._session_ok = True
        except ApiError:
            self._session_ok = False
        except Exception:  # noqa: BLE001
            self._session_ok = False
        self._session_checked_at = now
        return self._session_ok

    def clear_session(self) -> None:
        self.session.cookies.clear()
        self._session_ok = False
        self._session_checked_at = 0.0
        try:
            os.remove(SESSION_FILE)
        except OSError:
            pass

    # ---------- mtop ----------
    def mtop(self, api: str, data: dict, *, version: str = "1.0",
             spm_cnt: str = "a21ybx.personal.0.0",
             spm_pre: str = "a21ybx.personal.0.0",
             log_id: str = "workbench", retries: int = 3) -> dict:
        with self.lock:
            last_body: dict = {}
            for attempt in range(retries):
                token = self.cookie_value("_m_h5_tk").split("_")[0]
                t = str(int(time.time() * 1000))
                data_val = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
                sign = hashlib.md5(f"{token}&{t}&{APP_KEY}&{data_val}".encode("utf-8")).hexdigest()
                params = {
                    "jsv": "2.7.2", "appKey": APP_KEY, "t": t, "sign": sign,
                    "v": version, "type": "originaljson", "accountSite": "xianyu",
                    "dataType": "json", "timeout": "20000", "api": api,
                    "sessionOption": "AutoLoginOnly", "spm_cnt": spm_cnt,
                    "spm_pre": spm_pre, "log_id": log_id,
                }
                resp = self.session.post(
                    MTOP_URL.format(api=api, version=version),
                    params=params, data={"data": data_val},
                    headers=MTOP_HEADERS, timeout=25,
                )
                resp.raise_for_status()
                last_body = resp.json()
                ret = (last_body.get("ret") or [""])[0]
                if ret.startswith("SUCCESS"):
                    return last_body
                token_bootstrap = any(
                    marker in ret for marker in ("TOKEN_EMPTY", "TOKEN_EXOIRED", "TOKEN_EXPIRED")
                )
                if token_bootstrap and attempt + 1 < retries:
                    time.sleep(0.8)
                    continue
                raise ApiError(api, ret, last_body)
            return last_body

    # ---------- 扫码登录 ----------
    def _bootstrap_cookies(self) -> None:
        try:
            self.session.get("https://log.mmstat.com/eg.js", timeout=10)
        except requests.RequestException:
            pass
        cna = self.cookie_value("cna")
        if cna:
            self.session.cookies.set("cna", cna, domain=".goofish.com", path="/")
        for api in (
            "mtop.taobao.idlehome.home.webpc.feed",
            "mtop.gaia.nodejs.gaia.idle.data.gw.v2.index.get",
        ):
            try:
                self.session.post(
                    MTOP_URL.format(api=api, version="1.0"),
                    params={
                        "jsv": "2.7.2", "appKey": APP_KEY,
                        "t": str(int(time.time() * 1000)), "sign": "", "v": "1.0",
                        "type": "originaljson", "dataType": "json", "timeout": "20000",
                        "api": api, "sessionOption": "AutoLoginOnly",
                        "spm_cnt": "a21ybx.home.0.0",
                    },
                    data="data=%7B%7D", headers=MTOP_HEADERS, timeout=10,
                )
            except requests.RequestException:
                pass
        try:
            self.session.get(
                f"{PASSPORT}/mini_login.htm",
                params={
                    "lang": "zh_cn", "appName": "xianyu", "appEntrance": "web",
                    "styleType": "vertical", "isMobile": "false",
                    "qrCodeFirst": "false", "stie": "77",
                },
                headers={**PASSPORT_HEADERS, "Referer": "https://www.goofish.com/"},
                timeout=15,
            )
        except requests.RequestException:
            pass


class LoginFlow:
    def __init__(self, client: XianyuClient) -> None:
        self.client = client
        self.lock = threading.Lock()
        self.phase = "logged_in" if client.session_ok() else "logged_out"
        self.code_content = ""
        self.qr_t = ""
        self.qr_ck = ""
        self.xsrf = ""
        self.nickname = client.nickname()

    def start(self) -> dict:
        with self.lock:
            client = self.client
            client._bootstrap_cookies()
            xsrf = client.cookie_value("XSRF-TOKEN")
            cookie2 = client.cookie_value("cookie2")
            params = {
                "appName": "xianyu", "fromSite": "77", "appEntrance": "web",
                "_csrf_token": xsrf, "umidToken": "", "hsiz": cookie2,
                "bizParams": f"taobaoBizLoginFrom=web&renderRefer={quote('https://www.goofish.com/')}",
                "mainPage": "false", "isMobile": "false", "lang": "zh_CN",
                "returnUrl": "", "umidTag": "SERVER",
            }
            resp = client.session.get(
                f"{PASSPORT}/newlogin/qrcode/generate.do", params=params,
                headers={**PASSPORT_HEADERS, "Referer": f"{PASSPORT}/mini_login.htm"},
                timeout=10,
            )
            data = (resp.json().get("content") or {}).get("data") or {}
            if not data.get("codeContent"):
                raise ApiError("qrcode.generate", "没有拿到 codeContent", resp.json())
            self.code_content = data["codeContent"]
            self.qr_t = str(data.get("t") or "")
            self.qr_ck = str(data.get("ck") or "")
            self.xsrf = xsrf
            self.phase = "qr_pending"
            return {"codeContent": self.code_content, "phase": self.phase}

    def poll(self) -> dict:
        with self.lock:
            if self.phase == "logged_in":
                return {"phase": self.phase, "nickname": self.client.nickname()}
            if not self.qr_t:
                return {"phase": "logged_out"}
            client = self.client
            query_url = f"{PASSPORT}/newlogin/qrcode/query.do"
            body = {
                "appName": "xianyu", "fromSite": "77", "appEntrance": "web",
                "_csrf_token": self.xsrf, "umidToken": "",
                "hsiz": client.cookie_value("cookie2"),
                "bizParams": f"taobaoBizLoginFrom=web&renderRefer={quote('https://www.goofish.com/')}",
                "mainPage": "false", "isMobile": "false", "lang": "zh_CN",
                "returnUrl": "", "umidTag": "SERVER", "navlanguage": "en",
                "navUserAgent": UA, "navPlatform": "Win32", "isIframe": "true",
                "documentReferer": "https://www.goofish.com/", "defaultView": "sms",
                "t": self.qr_t, "ck": self.qr_ck,
            }
            resp = client.session.post(
                f"{query_url}?appName=xianyu&fromSite=77", data=body,
                headers={**PASSPORT_HEADERS,
                         "Content-Type": "application/x-www-form-urlencoded",
                         "Origin": PASSPORT, "Referer": f"{PASSPORT}/mini_login.htm"},
                timeout=10,
            )
            qdata = (resp.json().get("content") or {}).get("data") or {}
            status = qdata.get("qrCodeStatus", "")
            if status == "NEW":
                self.phase = "qr_pending"
            elif status == "SCANNED":
                self.phase = "scanned"
            elif status == "CONFIRMED":
                self._finish(qdata)
            elif status == "EXPIRED":
                self.phase = "expired"
            return {"phase": self.phase, "nickname": self.client.nickname()}

    def _finish(self, qdata: dict) -> None:
        client = self.client
        token = qdata.get("token") or qdata.get("lgToken")
        if not token and not client.cookie_value("unb"):
            raise ApiError("qrcode.query", "已确认但没有 login_token")
        if token:
            client.session.post(
                f"{PASSPORT}/login_token/login.do",
                params={"token": token, "subFlow": "DIALOG_CHECK_LOGIN_RPC",
                        "nextCode": "0018", "bizScene": "qrcode", "confirm": "true"},
                data={"deviceId": client.cookie_value("cna")},
                headers={**PASSPORT_HEADERS,
                         "Content-Type": "application/x-www-form-urlencoded",
                         "Origin": PASSPORT, "Referer": f"{PASSPORT}/mini_login.htm"},
                timeout=10,
            )
        # 刷新 mtop token
        try:
            client.session.post(
                MTOP_URL.format(api="mtop.idle.web.user.page.nav", version="1.0"),
                params={
                    "jsv": "2.7.2", "appKey": APP_KEY,
                    "t": str(int(time.time() * 1000)), "sign": "", "v": "1.0",
                    "type": "originaljson", "dataType": "json", "timeout": "20000",
                    "api": "mtop.idle.web.user.page.nav", "sessionOption": "AutoLoginOnly",
                    "spm_cnt": "a21ybx.home.0.0",
                },
                data="data=%7B%7D", headers=MTOP_HEADERS, timeout=10,
            )
        except requests.RequestException:
            pass
        client.save_session()
        self.phase = "logged_in"
        self.nickname = client.nickname()


def parse_user_id(text: str) -> str:
    text = (text or "").strip()
    if text.isdigit():
        return text
    match = re.search(r"[?&]userId=([^&#\s]+)", text)
    if match:
        return match.group(1)
    return ""


def card_to_item(card: dict) -> dict | None:
    card_data = card.get("cardData") or {}
    detail = card_data.get("detailParams") or {}
    item_id = str(detail.get("itemId") or card_data.get("id") or "").strip()
    if not item_id:
        return None
    title = (card_data.get("title") or detail.get("title") or "").replace("\u200b", "").strip()
    price = (card_data.get("priceInfo") or {}).get("price") or detail.get("soldPrice") or ""
    pic_info = card_data.get("picInfo") or {}
    status = card_data.get("itemStatus", "")
    label_blob = json.dumps(card_data.get("itemLabelDataVO") or {}, ensure_ascii=False)
    want_match = re.search(r"(\d+)\s*人想要", label_blob)
    return {
        "key": f"src-{item_id}",
        "sourceItemId": item_id,
        "title": title,
        "priceYuan": str(price) if price not in (None, "") else "",
        "picUrl": pic_info.get("picUrl") or detail.get("picUrl") or "",
        "statusLabel": "在售" if str(status) in ("0", "") else str(status),
        "wantCount": int(want_match.group(1)) if want_match else None,
        "publishedAt": None,
    }


class CollectJob:
    def __init__(self, client: XianyuClient) -> None:
        self.client = client
        self.lock = threading.Lock()
        self.status = "idle"
        self.fetched = 0
        self.total = 0
        self.items: list[dict] = []
        self.error = ""
        self.warning = ""
        self.user_id = ""

    def snapshot(self, include_items: bool = True) -> dict:
        with self.lock:
            data = {
                "status": self.status,
                "fetched": self.fetched,
                "total": self.total,
                "error": self.error,
                "warning": self.warning,
                "userId": self.user_id,
            }
            if include_items and self.status == "done":
                data["items"] = list(self.items)
            return data

    def start(self, user_id: str) -> None:
        with self.lock:
            if self.status == "collecting":
                raise ApiError("collect", "已有采集任务在运行")
            self.status = "collecting"
            self.fetched = 0
            self.total = 0
            self.items = []
            self.error = ""
            self.warning = ""
            self.user_id = user_id
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        client = self.client
        try:
            page = 1
            group: dict = {}
            next_model = None
            next_num = None
            seen: dict[str, dict] = {}
            while page <= MAX_COLLECT_PAGES:
                data = {"pageNumber": page, "userId": self.user_id, "pageSize": 20}
                if page == 1:
                    data["needGroupInfo"] = True
                else:
                    data.update({
                        "groupName": group.get("groupName"),
                        "groupId": group.get("groupId"),
                        "defaultGroup": group.get("defaultGroup"),
                        "nextPageModel": next_model,
                        "nextPageNum": next_num,
                    })
                try:
                    body = client.mtop("mtop.idle.web.xyh.item.list", data,
                                       log_id="workbench_collect")
                except ApiError as exc:
                    limit_hit = (
                        "FAIL_BIZ_FORBIDDEN" in exc.ret
                        or "最大可查看页数" in exc.ret
                        or "最大可查看商品数" in exc.ret
                    )
                    if not limit_hit:
                        raise
                    with self.lock:
                        self.warning = (
                            f"平台查看上限：仅能拉到前 {page - 1} 页（约 {self.fetched} 条），"
                            f"已保留；完整清单需换策略（分组/排序分批）"
                        )
                    break
                page_data = body.get("data") or {}
                if page == 1:
                    groups = page_data.get("itemGroupList") or []
                    group = groups[0] if groups else {}
                    self.total = int(group.get("itemNumber") or 0)
                cards = page_data.get("cardList") or []
                for card in cards:
                    item = card_to_item(card)
                    if item and item["key"] not in seen:
                        seen[item["key"]] = item
                with self.lock:
                    self.items = list(seen.values())
                    self.fetched = len(self.items)
                    if self.total < self.fetched:
                        self.total = self.fetched
                next_flag = page_data.get("nextPage")
                next_model = page_data.get("nextPageModel")
                next_num = page_data.get("nextPageNum")
                if not next_flag or not cards:
                    break
                page += 1
                time.sleep(0.45 + random.uniform(0, 0.25))
            with self.lock:
                self.status = "done"
        except Exception as exc:  # noqa: BLE001
            with self.lock:
                self.status = "error"
                self.error = str(exc)


def normalize_title(text: str, limit: int = 30) -> str:
    """闲鱼标题上限约 30 字：去掉零宽字符、压成单行、超长截断。"""
    cleaned = (text or "").replace("\u200b", "").replace("\n", " ").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:limit].strip()


def build_publish_payload(template: dict, item_do: dict, uploaded: list[dict]) -> dict:
    drop = ("itemId", "uniqueCode", "redirectUrl", "jumpUrl", "itemTimestampDTO")
    payload = {k: v for k, v in template.items() if k not in drop}
    title = normalize_title(item_do.get("title") or "")
    desc = (item_do.get("desc") or "").replace("\u200b", "").strip()
    text = title + (("\n\n" + desc) if desc else "")
    rich = {
        "type": None,
        "children": [{"type": "Element",
                      "children": [{"type": "Text", "text": text, "properties": {}}],
                      "properties": {}}],
        "properties": {}, "version": "1.0",
    }
    payload["itemTextDTO"] = {
        "titleDescSeparate": "false", "title": title, "desc": text,
        "wlDescription": text,
        "richTextDesc": json.dumps(rich, ensure_ascii=False),
    }
    payload["imageInfoDOList"] = [
        {"major": "true" if index == 0 else "false",
         "widthSize": str(image.get("width") or "800"),
         "heightSize": str(image.get("height") or "800"),
         "type": "0", "url": image["url"],
         "extraInfo": {"raw": "false", "isT": "false", "isH": "false"}}
        for index, image in enumerate(uploaded)
    ]
    price = item_do.get("soldPrice") or item_do.get("minPrice") or "3.99"
    payload["itemPriceDTO"] = {
        "origPriceInCent": "0", "noBargain": "false",
        "idleCoinDeductionPercent": "20",
        "priceInCent": str(int(round(float(price) * 100))),
    }
    payload["quantity"] = "1"
    return payload


class PublishJob:
    def __init__(self, client: XianyuClient, collect: CollectJob) -> None:
        self.client = client
        self.collect = collect
        self.lock = threading.Lock()
        self.status = "idle"
        self.order: list[str] = []
        self.selected_items: dict[str, dict] = {}
        self.results: dict[str, dict] = {}
        self.summary = {"total": 0, "published": 0, "rolledBack": 0, "failed": 0}
        self.error = ""

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "status": self.status,
                "order": list(self.order),
                "results": dict(self.results),
                "summary": dict(self.summary),
                "error": self.error,
            }

    def start(self, items: list[dict], interval_seconds: float) -> None:
        with self.lock:
            if self.status == "running":
                raise ApiError("publish", "已有发布任务在运行")
            self.status = "running"
            self.selected_items = {item["key"]: item for item in items}
            self.order = [item["key"] for item in items]
            self.results = {
                item["key"]: {"key": item["key"], "title": item.get("title") or "",
                              "status": "queued"}
                for item in items
            }
            self.summary = {"total": len(items), "published": 0, "rolledBack": 0, "failed": 0}
            self.error = ""
        threading.Thread(target=self._run, args=(list(self.order), interval_seconds),
                         daemon=True).start()

    def _items_by_key(self) -> dict[str, dict]:
        with self.collect.lock:
            return {item["key"]: item for item in self.collect.items}

    def _own_template(self) -> dict:
        client = self.client
        own = client.mtop("mtop.idle.web.xyh.item.list",
                          {"pageNumber": 1, "userId": client.unb(), "pageSize": 20,
                           "needGroupInfo": True},
                          log_id="workbench_own_items")
        own_ids = []
        for card in (own.get("data") or {}).get("cardList") or []:
            card_data = card.get("cardData") or {}
            item_id = (card_data.get("detailParams") or {}).get("itemId") or card_data.get("id")
            if item_id:
                own_ids.append(str(item_id))
        if not own_ids:
            raise ApiError("own_items", "自己店铺没有在售商品，无法取默认字段")
        detail = client.mtop("mtop.idle.pc.idleitem.editDetail", {"itemId": own_ids[0]},
                             log_id="workbench_own_template")
        return detail.get("data") or {}

    def _publish_one(self, template: dict, item: dict) -> dict:
        client = self.client
        key = item["key"]
        try:
            detail = client.mtop("mtop.taobao.idle.pc.detail",
                                 {"itemId": item["sourceItemId"]},
                                 log_id="workbench_seed_detail")
            item_do = (detail.get("data") or {}).get("itemDO") or {}
            if not item_do.get("title"):
                raise ApiError("item.detail", "商品详情为空（可能已删除）")
            uploaded = []
            for image in (item_do.get("imageInfos") or [])[:MAX_IMAGES]:
                url = image.get("url") or ""
                if not url:
                    continue
                request = urllib.request.Request(
                    url, headers={"User-Agent": UA, "Referer": "https://www.goofish.com/"})
                with urllib.request.urlopen(request, timeout=25) as resp:
                    raw = resp.read()
                    ctype = (resp.headers.get("Content-Type") or "image/jpeg").split(";")[0]
                ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}.get(
                    ctype, ".jpg")
                upload = client.session.post(
                    "https://stream-upload.goofish.com/api/upload.api",
                    params={"floderId": "0", "appkey": "xy_chat", "_input_charset": "utf-8"},
                    headers={"accept": "*/*", "origin": "https://www.goofish.com",
                             "referer": "https://www.goofish.com/", "user-agent": UA},
                    files={"file": (f"item{len(uploaded) + 1}{ext}", raw, ctype)},
                    verify=False, timeout=60,
                )
                upload.raise_for_status()
                obj = upload.json().get("object") or {}
                if obj.get("url"):
                    pix = obj.get("pix") or "800x800"
                    width, height = (pix.split("x") + ["800"])[:2]
                    uploaded.append({"url": obj["url"], "width": width, "height": height})
            if not uploaded:
                raise ApiError("image.upload", "没有成功上传任何图片")
            payload = build_publish_payload(template, item_do, uploaded)
            payload["uniqueCode"] = uuid.uuid4().hex
            payload["bizcode"] = "pcMainPublish"
            payload["publishScene"] = "pcMainPublish"
            payload["sourceId"] = "publish"
            published = client.mtop("mtop.idle.pc.idleitem.publish", payload,
                                    spm_cnt="a21ybx.publish.0.0",
                                    spm_pre="a21ybx.publish.0.0",
                                    log_id="workbench_publish")
            publish_data = published.get("data") or {}
            item_id = str(publish_data.get("itemId") or publish_data.get("id") or "")
            if not item_id:
                raise ApiError("item.publish", "发布返回没有 itemId", published)
            time.sleep(1.6)
            verify = client.mtop("mtop.taobao.idle.pc.detail", {"itemId": item_id},
                                 log_id="workbench_verify")
            verified = (verify.get("data") or {}).get("itemDO") or {}
            expected = payload["itemTextDTO"]["title"]
            actual = (verified.get("title") or "").strip()
            status = str(verified.get("itemStatus"))
            truncated_by_platform = bool(actual) and actual != expected and expected.startswith(actual)
            if (actual != expected and not truncated_by_platform) or status == "-2":
                client.mtop("mtop.taobao.idle.item.downshelf", {"itemId": item_id},
                            version="2.0", log_id="workbench_rollback")
                return {"key": key, "title": item.get("title") or expected,
                        "status": "rolled_back", "itemId": item_id,
                        "error": f"自检失败（标题={actual!r} 状态={status}），已下架"}
            note = ""
            if truncated_by_platform:
                note = f"平台把标题截断为 {len(actual)} 字（原标题 {len(expected)} 字）"
            return {"key": key, "title": item.get("title") or expected,
                    "status": "published", "itemId": item_id, "note": note}
        except Exception as exc:  # noqa: BLE001
            return {"key": key, "title": item.get("title") or "",
                    "status": "failed", "error": str(exc)}

    def _run(self, keys: list[str], interval_seconds: float) -> None:
        client = self.client
        try:
            template = self._own_template()
            fallback_items = self._items_by_key()
            for index, key in enumerate(keys):
                item = self.selected_items.get(key) or fallback_items.get(key)
                with self.lock:
                    self.results.setdefault(key, {"key": key, "title": "", "status": "queued"})
                if not item or not item.get("sourceItemId"):
                    result = {"key": key, "title": item.get("title", "") if item else "",
                              "status": "failed",
                              "error": "缺少该条目的源商品 ID（请刷新页面重新勾选后重试）"}
                else:
                    result = self._publish_one(template, item)
                with self.lock:
                    self.results[key] = result
                    if result["status"] == "published":
                        self.summary["published"] += 1
                    elif result["status"] == "rolled_back":
                        self.summary["rolledBack"] += 1
                    else:
                        self.summary["failed"] += 1
                if index + 1 < len(keys):
                    time.sleep(max(0.0, interval_seconds) + random.uniform(0, 2.0))
            with self.lock:
                self.status = "done"
        except Exception as exc:  # noqa: BLE001
            with self.lock:
                self.status = "error"
                self.error = str(exc)


class State:
    def __init__(self) -> None:
        self.client = XianyuClient()
        self.login = LoginFlow(self.client)
        self.collect = CollectJob(self.client)
        self.publish = PublishJob(self.client, self.collect)
        # 延迟导入：local_library 反过来依赖本模块的客户端与发布工具。
        # 直接运行时本模块名为 __main__，先登记别名，避免 local_library 再导入一份。
        import sys
        sys.modules.setdefault("serve_workbench", sys.modules[__name__])
        from local_library import LocalLibrary
        from auto_delivery import DeliveryService
        self.local = LocalLibrary(self.client)
        self.auto = DeliveryService(self.client)
        if self.auto.enabled:
            self.auto.start()


STATE: State | None = None


def json_response(handler: BaseHTTPRequestHandler, status: int, payload: dict) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.send_header("Access-Control-Allow-Headers", "Content-Type")
    handler.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
    handler.end_headers()
    handler.wfile.write(body)


class Handler(BaseHTTPRequestHandler):
    server_version = "XianyuWorkbench/0.1"

    def log_message(self, fmt: str, *args) -> None:  # 安静一点
        print(f"[http] {fmt % args}", flush=True)

    def do_OPTIONS(self) -> None:  # noqa: N802
        json_response(self, 204, {})

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}

    def _serve_local_image(self, query: dict) -> None:
        assert STATE is not None
        raw = (query.get("path") or [""])[0]
        try:
            image_path = STATE.local.resolve_image(raw)
            with open(image_path, "rb") as fh:
                body = fh.read()
        except (ApiError, OSError) as exc:
            json_response(self, 404, {"error": str(exc)})
            return
        ext = os.path.splitext(image_path)[1].lower()
        ctype = {".png": "image/png", ".webp": "image/webp"}.get(ext, "image/jpeg")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=300")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        assert STATE is not None
        from urllib.parse import parse_qs, urlparse
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        if path == "/api/local/image":
            self._serve_local_image(query)
            return
        try:
            if path == "/api/health":
                session_ok = STATE.client.session_ok()
                if session_ok != STATE.client.logged_in():
                    # 会话失效时同步一下登录流程状态，让前端回到登录页
                    STATE.login.phase = "logged_in" if session_ok else "logged_out"
                json_response(self, 200, {
                    "ok": True,
                    "loggedIn": session_ok,
                    "hasCookies": STATE.client.logged_in(),
                    "nickname": STATE.client.nickname() if session_ok else "",
                    "unb": STATE.client.unb() if session_ok else "",
                })
            elif path == "/api/login/status":
                json_response(self, 200, STATE.login.poll())
            elif path == "/api/collect/status":
                json_response(self, 200, STATE.collect.snapshot())
            elif path == "/api/publish/status":
                json_response(self, 200, STATE.publish.snapshot())
            elif path == "/api/local/status":
                json_response(self, 200, STATE.local.snapshot())
            elif path == "/api/local/config":
                json_response(self, 200, {"config": STATE.local.config()})
            elif path == "/api/local/templates":
                json_response(self, 200, {"items": STATE.local.list_templates()})
            elif path == "/api/local/extract/status":
                json_response(self, 200, STATE.local.extract_snapshot())
            elif path == "/api/local/publish/status":
                json_response(self, 200, STATE.local.publish_snapshot())
            elif path == "/api/auto/status":
                json_response(self, 200, STATE.auto.snapshot())
            elif path == "/api/session":
                session_ok = STATE.client.session_ok()
                json_response(self, 200, {
                    "loggedIn": session_ok,
                    "hasCookies": STATE.client.logged_in(),
                    "nickname": STATE.client.nickname() if session_ok else "",
                    "unb": STATE.client.unb() if session_ok else "",
                })
            else:
                json_response(self, 404, {"error": f"unknown path {path}"})
        except ApiError as exc:
            json_response(self, 400, {"error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            json_response(self, 500, {"error": str(exc)})

    def do_POST(self) -> None:  # noqa: N802
        assert STATE is not None
        from urllib.parse import urlparse
        path = urlparse(self.path).path
        body = self._body()
        try:
            if path == "/api/login/qr":
                json_response(self, 200, STATE.login.start())
            elif path == "/api/logout":
                STATE.client.clear_session()
                STATE.login.phase = "logged_out"
                STATE.login.qr_t = ""
                json_response(self, 200, {"ok": True})
            elif path == "/api/collect":
                if not STATE.client.session_ok():
                    json_response(self, 401, {"error": "登录态已过期，请重新扫码登录"})
                    return
                user_id = parse_user_id(str(body.get("profileUrl") or body.get("userId") or ""))
                if not user_id:
                    json_response(self, 400, {"error": "无法从主页链接解析 userId"})
                    return
                STATE.collect.start(user_id)
                json_response(self, 200, {"started": True, "userId": user_id})
            elif path == "/api/publish":
                if not STATE.client.session_ok():
                    json_response(self, 401, {"error": "登录态已过期，请重新扫码登录"})
                    return
                raw_items = body.get("items")
                items: list[dict] = []
                if isinstance(raw_items, list) and raw_items:
                    for raw in raw_items:
                        if not isinstance(raw, dict):
                            continue
                        key = str(raw.get("key") or "").strip()
                        source_id = str(raw.get("sourceItemId") or "").strip()
                        if not key or not source_id:
                            continue
                        items.append({
                            "key": key,
                            "sourceItemId": source_id,
                            "title": str(raw.get("title") or ""),
                            "priceYuan": str(raw.get("priceYuan") or ""),
                            "statusLabel": str(raw.get("statusLabel") or "在售"),
                        })
                else:
                    # 兼容旧客户端：仅传 keys 时从当前采集结果补齐
                    keys = body.get("keys") or []
                    current = {item["key"]: item for item in STATE.collect.snapshot().get("items", [])}
                    for key in keys if isinstance(keys, list) else []:
                        item = current.get(str(key))
                        if item:
                            items.append(item)
                if not items:
                    json_response(self, 400, {"error": "没有可发布的条目（缺少 key 或源商品 ID）"})
                    return
                if len(items) > 50:
                    json_response(self, 400, {"error": "单批最多 50 条（建议先小批量验证再放大）"})
                    return
                interval = float(body.get("intervalSeconds") or 6)
                STATE.publish.start(items, interval)
                json_response(self, 200, {"started": True, "count": len(items)})
            elif path == "/api/local/scan":
                folder = str(body.get("folder") or "").strip()
                if not folder:
                    json_response(self, 400, {"error": "请填写 PDF 文件夹路径"})
                    return
                result = STATE.local.scan(folder)
                json_response(self, 200, {"ok": True, **result,
                                          "config": STATE.local.config()})
            elif path == "/api/local/extract":
                folder = str(body.get("folder") or "").strip() or STATE.local.folder
                if not folder:
                    json_response(self, 400, {"error": "请先扫描或填写资料库文件夹"})
                    return
                json_response(self, 200, STATE.local.start_extract(folder))
            elif path == "/api/local/config":
                patch = body.get("config") if isinstance(body.get("config"), dict) else body
                json_response(self, 200, {"config": STATE.local.update_config(patch)})
            elif path == "/api/local/preflight":
                items = body.get("items")
                if not isinstance(items, list) or not items:
                    json_response(self, 400, {"error": "没有需要预检的条目"})
                    return
                template = str(body.get("templateItemId")
                               or STATE.local.config().get("templateItemId") or "")
                json_response(self, 200, STATE.local.preflight(items, template))
            elif path == "/api/local/publish":
                if not STATE.client.session_ok():
                    json_response(self, 401, {"error": "登录态已过期，请重新扫码登录"})
                    return
                items = body.get("items")
                if not isinstance(items, list) or not items:
                    json_response(self, 400, {"error": "没有可发布的条目"})
                    return
                config = STATE.local.config()
                template = str(body.get("templateItemId")
                               or config.get("templateItemId") or "")
                interval = float(body.get("intervalSeconds")
                                 or config.get("intervalSeconds") or 6)
                result = STATE.local.start_publish(
                    items, template, interval, bool(body.get("dryRun")))
                json_response(self, 200, result)
            elif path == "/api/auto/toggle":
                if not STATE.client.session_ok():
                    json_response(self, 401, {"error": "登录态已过期，请重新扫码登录"})
                    return
                json_response(self, 200, STATE.auto.set_enabled(bool(body.get("enabled"))))
            elif path == "/api/auto/check":
                if not STATE.client.session_ok():
                    json_response(self, 401, {"error": "登录态已过期，请重新扫码登录"})
                    return
                result = STATE.auto.poll_once(dry_run=bool(body.get("dryRun")))
                json_response(self, 200, {
                    "result": result, "status": STATE.auto.snapshot(),
                })
            elif path == "/api/auto/interval":
                json_response(self, 200, STATE.auto.set_interval(
                    float(body.get("seconds") or 10)))
            elif path == "/api/auto/import":
                name = str(body.get("name") or "分享结果导出.csv").strip()[:120]
                text = str(body.get("text") or "")
                if not text.strip():
                    json_response(self, 400, {"error": "CSV 内容为空"})
                    return
                if len(text) > 5 * 1024 * 1024:
                    json_response(self, 413, {"error": "CSV 太大（上限 5MB）"})
                    return
                json_response(self, 200, {
                    "ok": True, **STATE.auto.import_csv(name, text)})
            else:
                json_response(self, 404, {"error": f"unknown path {path}"})
        except ApiError as exc:
            json_response(self, 409 if "已有" in str(exc) else 400, {"error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            json_response(self, 500, {"error": str(exc)})


def main() -> None:
    global STATE
    parser = argparse.ArgumentParser(description="闲鱼工作台本地后端")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5190)
    args = parser.parse_args()
    STATE = State()
    print(f"[backend] 会话状态: {'有效 ' + STATE.client.nickname() if STATE.client.session_ok() else ('cookie 存在但已失效，需重新扫码' if STATE.client.logged_in() else '未登录')}")
    print(f"[backend] listening on http://{args.host}:{args.port}")
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
