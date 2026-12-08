#!/usr/bin/env python3
"""闲鱼虚拟资料自动发货：轮询卖家已售订单，付款后自动发送网盘链接。

核心链路：
    mtop.taobao.idle.trade.merchant.sold.get  拉卖家已售订单
      → orderStatus=待发货 且 paySuccessTime 非空
      → itemId 匹配 data/delivery_links.json
      → WebSocket 建会话 + 发送文本（夸克链接）
      → data/delivery_state.json 去重，data/delivery_log.jsonl 留痕

用法：
    py -3.13 scripts/auto_delivery.py --once --dry-run   # 只看不发
    py -3.13 scripts/auto_delivery.py --once              # 检查一次并发送
    py -3.13 scripts/auto_delivery.py --watch             # 常驻轮询
    py -3.13 scripts/auto_delivery.py --mark-sent <订单号> # 标记历史订单已发

安全默认：data/delivery_links.json 的 enabled=false 时只记录不发。
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import inspect
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import serve_workbench as wb  # noqa: E402

import websockets  # noqa: E402

DATA_DIR = os.path.join(wb.ROOT, "data")
LINKS_PATH = os.path.join(DATA_DIR, "delivery_links.json")
STATE_PATH = os.path.join(DATA_DIR, "delivery_state.json")
LOG_PATH = os.path.join(DATA_DIR, "delivery_log.jsonl")

PAID_STATUSES = ("待发货", "等待发货")
IM_APP_KEY = "444e9908a51d1cb236a27862abc769c9"
TITLE_SUFFIX_RE = re.compile(r"\s*(PDF\s*电子版|电子版|PDF)$", re.IGNORECASE)
DEFAULT_TEMPLATE = (
    "你好，你拍的《{title}》资料链接：\n{url}\n"
    "复制链接打开夸克APP即可保存。{codeLine}"
)


def _load_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _write_json(path: str, payload) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def append_log(record: dict) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(LOG_PATH, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def device_id_for(user_id: str) -> str:
    digest = hashlib.md5(str(user_id).encode("utf-8")).hexdigest()
    return (f"{digest[:8]}-{digest[8:12]}-{digest[12:16]}-"
            f"{digest[16:20]}-{digest[20:]}-{user_id}")


def _mid() -> str:
    return f"{int(time.time() * 1000)} 0"


def _uuid() -> str:
    return f"-{int(time.time() * 1000)}1"


def _cookie_string(client) -> str:
    return "; ".join(
        f"{ck.name}={ck.value}" for ck in client.session.cookies
        if ck.domain and "goofish.com" in ck.domain
    )


def _contains_text(node, needle: str) -> bool:
    if isinstance(node, str):
        return bool(needle) and needle in node
    if isinstance(node, dict):
        return any(_contains_text(value, needle) for value in node.values())
    if isinstance(node, list):
        return any(_contains_text(value, needle) for value in node)
    return False


def _find_cid(node) -> str:
    if isinstance(node, dict):
        chat = node.get("singleChatConversation")
        if isinstance(chat, dict) and chat.get("cid"):
            return str(chat["cid"]).split("@")[0]
        if node.get("cid") and isinstance(node.get("cid"), str) and "@goofish" in node["cid"]:
            return node["cid"].split("@")[0]
        for value in node.values():
            found = _find_cid(value)
            if found:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _find_cid(value)
            if found:
                return found
    return ""


async def _send_ws(client, buyer_id: str, item_id: str, text: str) -> dict:
    """建立/复用单聊会话并发送一条文本，返回 {ok, cid, messageId, error}。"""
    user_id = client.unb()
    device = device_id_for(user_id)
    token_body = client.mtop(
        "mtop.taobao.idlemessage.pc.login.token",
        {"appKey": IM_APP_KEY, "deviceId": device},
        version="1.0", spm_cnt="a21ybx.im.0.0", log_id="auto_delivery_token",
    )
    token = (token_body.get("data") or {}).get("accessToken") or ""
    if not token:
        return {"ok": False, "error": "获取 IM token 失败"}

    headers = {
        "Cookie": _cookie_string(client),
        "Host": "wss-goofish.dingtalk.com",
        "Connection": "Upgrade",
        "Pragma": "no-cache",
        "Cache-Control": "no-cache",
        "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36"),
        "Origin": "https://www.goofish.com",
        "Accept-Encoding": "gzip, deflate, br, zstd",
        "Accept-Language": "zh-CN,zh;q=0.9",
    }
    connect_params = inspect.signature(websockets.connect).parameters
    kwargs = ({"additional_headers": headers} if "additional_headers" in connect_params
              else {"extra_headers": headers})

    async def ack(ws, message):
        h = message.get("headers") or {}
        await ws.send(json.dumps({"code": 200, "headers": {
            "mid": h.get("mid") or _mid(), "sid": h.get("sid", ""),
        }}))

    try:
        async with websockets.connect("wss://wss-goofish.dingtalk.com/", **kwargs) as ws:
            await ws.send(json.dumps({"lwp": "/reg", "headers": {
                "cache-header": "app-key token ua wv", "app-key": IM_APP_KEY,
                "token": token,
                "ua": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36 "
                       "DingTalk(2.1.5) OS(Windows/10) Browser(Chrome/133.0.0.0) "
                       "DingWeb/2.1.5 IMPaaS DingWeb/2.1.5"),
                "dt": "j", "wv": "im:3,au:3,sy:6", "sync": "0,0;0;0;",
                "did": device, "mid": _mid(),
            }}))
            now = int(time.time() * 1000)
            await ws.send(json.dumps({"lwp": "/r/SyncStatus/ackDiff",
                                      "headers": {"mid": _mid()},
                                      "body": [{"pipeline": "sync", "tooLong2Tag": "PNM,1",
                                                "channel": "sync", "topic": "sync",
                                                "highPts": 0, "pts": now * 1000,
                                                "seq": 0, "timestamp": now}]}))

            # 等握手完成，再建会话
            deadline = time.time() + 12
            while time.time() < deadline:
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=max(1, deadline - time.time()))
                except asyncio.TimeoutError:
                    break
                message = json.loads(raw)
                await ack(ws, message)
                if message.get("lwp") == "/s/vulcan":
                    break

            await ws.send(json.dumps({"lwp": "/r/SingleChatConversation/create",
                                      "headers": {"mid": _mid()},
                                      "body": [{
                                          "pairFirst": f"{buyer_id}@goofish",
                                          "pairSecond": f"{user_id}@goofish",
                                          "bizType": "1",
                                          "extension": {"itemId": item_id},
                                          "ctx": {"appVersion": "1.0", "platform": "web"},
                                      }]}))
            cid = ""
            deadline = time.time() + 15
            while time.time() < deadline and not cid:
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=max(1, deadline - time.time()))
                except asyncio.TimeoutError:
                    break
                message = json.loads(raw)
                await ack(ws, message)
                cid = _find_cid(message.get("body"))
            if not cid:
                return {"ok": False, "error": "建会话超时，未拿到 cid"}

            payload = {"contentType": 1, "text": {"text": text}}
            data_b64 = str(base64.b64encode(
                json.dumps(payload, ensure_ascii=False).encode("utf-8")), "utf-8")
            await ws.send(json.dumps({
                "lwp": "/r/MessageSend/sendByReceiverScope",
                "headers": {"mid": _mid()},
                "body": [{
                    "uuid": _uuid(), "cid": f"{cid}@goofish", "conversationType": 1,
                    "content": {"contentType": 101,
                                "custom": {"type": 1, "data": data_b64}},
                    "redPointPolicy": 0, "extension": {"extJson": "{}"},
                    "ctx": {"appVersion": "1.0", "platform": "web"},
                    "mtags": {}, "msgReadStatusSetting": 1,
                }, {"actualReceivers": [f"{buyer_id}@goofish", f"{user_id}@goofish"]}],
            }))

            message_id = ""
            deadline = time.time() + 10
            while time.time() < deadline:
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=max(1, deadline - time.time()))
                except asyncio.TimeoutError:
                    break
                message = json.loads(raw)
                await ack(ws, message)
                body_text = json.dumps(message.get("body") or {}, ensure_ascii=False)
                first_line = text.splitlines()[0] if text else ""
                if first_line and (_contains_text(message.get("body"), first_line)
                                   or first_line in body_text):
                    m = re.search(r'"messageId"\s*:\s*"([^"]+)"', body_text)
                    if m:
                        message_id = m.group(1)
                    return {"ok": True, "cid": cid, "messageId": message_id}
            return {"ok": True, "cid": cid, "messageId": message_id,
                    "note": "已发送，未等到回显"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


class DeliveryService:
    def __init__(self, client) -> None:
        self.client = client
        self.lock = threading.Lock()
        self.poll_lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.links = _load_json(LINKS_PATH, {})
        self.state = _load_json(STATE_PATH, {"orders": {}})
        self.status = {
            "running": False, "lastPollAt": "", "lastError": "",
            "orders": [], "sent": 0, "failed": 0, "skipped": 0,
        }

    # ---------- 配置 / 状态 ----------
    def reload(self) -> None:
        with self.lock:
            self.links = _load_json(LINKS_PATH, {"links": {}, "items": {}})
            self.state = _load_json(STATE_PATH, {"orders": {}})

    @property
    def enabled(self) -> bool:
        return bool(self.links.get("enabled"))

    def set_enabled(self, enabled: bool) -> dict:
        with self.lock:
            links = dict(self.links)
            links["enabled"] = bool(enabled)
            links["updatedAt"] = time.strftime("%Y-%m-%d %H:%M:%S")
            self.links = links
            _write_json(LINKS_PATH, links)
        if enabled:
            self.start()
        else:
            self.stop()
        return self.snapshot()

    def set_interval(self, seconds: float) -> dict:
        with self.lock:
            links = dict(self.links)
            links["intervalSeconds"] = max(3.0, float(seconds or 10))
            links["updatedAt"] = time.strftime("%Y-%m-%d %H:%M:%S")
            self.links = links
            _write_json(LINKS_PATH, links)
        return self.snapshot()

    def import_csv(self, source_name: str, text: str) -> dict:
        """导入 CSV 并立刻刷新内存里的 links，让轮询线程无需重启即可用新链接。"""
        with self.lock:
            stats = import_csv_text(source_name, text)
            self.links = _load_json(LINKS_PATH, {"links": {}, "items": {}})
        return stats

    def snapshot(self) -> dict:
        with self.lock:
            recent = list(self.status.get("recent") or [])
            if not recent:
                recent = sorted((self.state.get("orders") or {}).values(),
                                key=lambda item: str(item.get("at") or ""),
                                reverse=True)[:30]
            return {
                **self.status,
                "enabled": bool(self.links.get("enabled")),
                "intervalSeconds": float(self.links.get("intervalSeconds") or 10),
                "linkCount": len(self.links.get("links") or {}),
                "mappedItems": len(self.links.get("items") or {}),
                "processedOrders": len((self.state.get("orders") or {})),
                "recent": recent,
            }

    # ---------- 链接匹配 ----------
    def _resolve(self, item_id: str, item_title: str) -> dict | None:
        items = self.links.get("items") or {}
        links = self.links.get("links") or {}
        mapped = items.get(str(item_id))
        if isinstance(mapped, dict) and mapped.get("file") in links:
            entry = dict(links[mapped["file"]])
            entry["file"] = mapped["file"]
            return entry
        if isinstance(mapped, str) and mapped in links:
            entry = dict(links[mapped])
            entry["file"] = mapped
            return entry
        base = TITLE_SUFFIX_RE.sub("", (item_title or "").strip()).strip()
        if not base:
            return None
        for filename, entry in links.items():
            title = (entry.get("title") or "").strip()
            if title == base or (title and (title in item_title or base in title)):
                resolved = dict(entry)
                resolved["file"] = filename
                with self.lock:
                    items = dict(self.links.get("items") or {})
                    items[str(item_id)] = {"file": filename, "title": title}
                    self.links["items"] = items
                    _write_json(LINKS_PATH, self.links)
                return resolved
        return None

    def _render(self, entry: dict) -> str:
        template = self.links.get("messageTemplate") or DEFAULT_TEMPLATE
        code = (entry.get("code") or "").strip()
        return (template
                .replace("{title}", entry.get("title") or "")
                .replace("{url}", entry.get("url") or "")
                .replace("{codeLine}", f"\n提取码：{code}" if code else ""))

    # ---------- 订单轮询 ----------
    def fetch_orders(self) -> list[dict]:
        body = self.client.mtop(
            "mtop.taobao.idle.trade.merchant.sold.get",
            {"pageNumber": 1, "rowsPerPage": 20},
            version="1.0", spm_cnt="a21ybx.im.0.0", log_id="auto_delivery_orders",
        )
        return ((body.get("data") or {}).get("module") or {}).get("items") or []

    def poll_once(self, dry_run: bool = False) -> dict:
        with self.poll_lock:
            return self._poll_once(dry_run)

    def _poll_once(self, dry_run: bool) -> dict:
        self.reload()
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        result = {"checked": 0, "sent": 0, "failed": 0, "skipped": 0, "dryRun": dry_run}
        recent: list[dict] = []
        for order in self.fetch_orders():
            common = order.get("commonData") or {}
            result["checked"] += 1
            if not common.get("paySuccessTime"):
                continue
            if common.get("inRefund"):
                continue
            status = str(common.get("orderStatus") or "")
            if status not in PAID_STATUSES:
                continue
            order_id = str(common.get("orderId") or "")
            if not order_id:
                continue
            with self.lock:
                existing = (self.state.get("orders") or {}).get(order_id)
            if existing and existing.get("status") == "sent":
                result["skipped"] += 1
                continue

            item_id = str(common.get("itemId") or "")
            buyer = order.get("buyerInfoVO") or {}
            buyer_id = str(buyer.get("buyerId") or "")
            item_title = (order.get("itemVO") or {}).get("title") or ""
            entry = self._resolve(item_id, item_title)
            record = {
                "at": now, "orderId": order_id, "itemId": item_id,
                "itemTitle": item_title, "buyerId": buyer_id,
                "buyerNick": buyer.get("userNick") or "",
                "paySuccessTime": common.get("paySuccessTime"),
            }
            if not entry:
                record["status"] = "no_link"
                record["error"] = "该商品没有配置网盘链接"
                result["failed"] += 1
            elif dry_run or not self.enabled:
                record["status"] = "dry_run"
                record["message"] = self._render(entry)
                result["skipped"] += 1
            else:
                text = self._render(entry)
                send_result = asyncio.run(_send_ws(self.client, buyer_id, item_id, text))
                record.update(send_result)
                record["message"] = text
                record["status"] = "sent" if send_result.get("ok") else "failed"
                if send_result.get("ok"):
                    result["sent"] += 1
                else:
                    result["failed"] += 1

            with self.lock:
                self.state.setdefault("orders", {})[order_id] = record
                _write_json(STATE_PATH, self.state)
                self.status["lastPollAt"] = now
                recent.insert(0, record)
                self.status["recent"] = (recent + list(self.status.get("recent") or []))[:30]
                self.status["sent"] += result["sent"]
                self.status["failed"] += result["failed"]
            append_log(record)

        with self.lock:
            self.status["lastPollAt"] = now
            self.status["orders"] = recent or list(self.status.get("orders") or [])
            self.status["lastError"] = ""
        return result

    # ---------- 常驻 ----------
    def start(self, interval: float | None = None) -> None:
        with self.lock:
            if self.thread and self.thread.is_alive():
                return
            wait = float(interval or self.links.get("intervalSeconds") or 10)
            self.stop_event.clear()
            self.status["running"] = True
            self.thread = threading.Thread(target=self._run, args=(wait,), daemon=True)
            self.thread.start()

    def stop(self) -> None:
        with self.lock:
            self.stop_event.set()
            self.status["running"] = False

    def _run(self, interval: float) -> None:
        while not self.stop_event.is_set():
            try:
                self.poll_once(dry_run=False)
            except Exception as exc:  # noqa: BLE001
                with self.lock:
                    self.status["lastError"] = f"{type(exc).__name__}: {exc}"
                    self.status["lastPollAt"] = time.strftime("%Y-%m-%d %H:%M:%S")
            self.stop_event.wait(max(3.0, interval))


SHARE_URL_RE = re.compile(r"https://pan\.quark\.cn/s/[A-Za-z0-9]+")


def merge_share_csv(text: str, source_name: str, payload: dict | None = None) -> dict:
    """解析夸克网盘「分享结果导出」CSV 文本，合并进 delivery_links payload。

    输入列：创建分享状态 / 分享名 / 分享地址 / 提取码 / 分享时间；分享地址里
    带一段多行引号文本，用正则抓 `https://pan.quark.cn/s/...`。

    合并语义（只增不删）：同名分享覆盖 url、标题以新行为准、提取码仅在非空时
    覆盖；其余已有链接原样保留。纯内存操作，不写文件。

    返回 {"payload", "added", "updated", "skipped", "total", "linkCount",
          "problems", "source"}；problems 里记录被跳过的行号与原因。
    """
    import csv
    import io

    base = dict(payload or {})
    mapping = dict(base.get("links") or {})
    reader = csv.DictReader(io.StringIO((text or "").lstrip("\ufeff"), newline=""))
    added = updated = skipped = total = 0
    problems: list[dict] = []
    for row in reader:
        if not any(str(value or "").strip() for value in row.values()):
            continue
        total += 1
        name = str(row.get("分享名") or "").strip()
        status = str(row.get("创建分享状态") or "").strip()
        address = str(row.get("分享地址") or "")
        if not name:
            skipped += 1
            problems.append({"row": total, "name": "", "reason": "缺少分享名"})
            continue
        if status and status != "成功":
            skipped += 1
            problems.append({"row": total, "name": name, "reason": f"分享状态为「{status}」"})
            continue
        match = SHARE_URL_RE.search(address)
        if not match:
            skipped += 1
            problems.append({"row": total, "name": name, "reason": "分享地址里没有夸克链接"})
            continue
        title = re.sub(r"^\d+[_\-\s]*", "", Path(name).stem).strip()
        code = str(row.get("提取码") or "").strip()
        previous = mapping.get(name)
        if isinstance(previous, dict):
            entry = dict(previous)
            entry["url"] = match.group(0)
            entry["title"] = title or str(previous.get("title") or "")
            if code:
                entry["code"] = code
            mapping[name] = entry
            updated += 1
        else:
            mapping[name] = {"title": title, "url": match.group(0), "code": code}
            added += 1
    base["links"] = mapping
    base["source"] = source_name
    base["updatedAt"] = time.strftime("%Y-%m-%d %H:%M:%S")
    return {
        "payload": base,
        "source": source_name,
        "added": added,
        "updated": updated,
        "skipped": skipped,
        "total": total,
        "linkCount": len(mapping),
        "problems": problems,
    }


def import_csv_text(source_name: str, text: str) -> dict:
    """网页端入口：CSV 文本已在内存，合并后写回 delivery_links.json。

    返回 merge_share_csv 的统计（不含 payload 本身），供接口直接回给前端。
    """
    links = _load_json(LINKS_PATH, {})
    result = merge_share_csv(text, source_name, links)
    if result["added"] + result["updated"] == 0:
        detail = result["problems"][0]["reason"] if result["problems"] else "表头需包含「分享名」和「分享地址」两列"
        raise wb.ApiError(
            "导入 CSV",
            f"没有可导入的行（{detail}）；"
            "Excel 直接另存的中文 CSV 若是 GBK 编码，请另存为 UTF-8 CSV 再试",
        )
    _write_json(LINKS_PATH, result["payload"])
    return {key: value for key, value in result.items() if key != "payload"}


def import_share_csv(csv_path: str) -> int:
    """导入夸克分享结果 CSV（CLI 入口）：读文件 → merge_share_csv → 落盘。"""
    source = Path(csv_path)
    with source.open(encoding="utf-8-sig") as fh:
        text = fh.read()
    links = _load_json(LINKS_PATH, {})
    result = merge_share_csv(text, str(source), links)
    _write_json(LINKS_PATH, result["payload"])
    return result["added"] + result["updated"]


def main() -> int:
    parser = argparse.ArgumentParser(description="闲鱼虚拟资料自动发货")
    parser.add_argument("--once", action="store_true", help="只检查一次")
    parser.add_argument("--watch", action="store_true", help="常驻轮询")
    parser.add_argument("--dry-run", action="store_true", help="只记录不发送")
    parser.add_argument("--interval", type=float, default=10.0)
    parser.add_argument("--mark-sent", metavar="ORDER_ID", help="把订单标记为已发送")
    parser.add_argument("--import-csv", metavar="PATH", help="导入夸克分享结果 CSV")
    parser.add_argument("--enable", action="store_true", help="打开自动发送开关")
    parser.add_argument("--disable", action="store_true", help="关闭自动发送开关")
    args = parser.parse_args()

    if args.import_csv:
        count = import_share_csv(args.import_csv)
        print(f"imported {count} links -> {LINKS_PATH}")
        return 0

    if args.enable or args.disable:
        links = _load_json(LINKS_PATH, {})
        links["enabled"] = bool(args.enable)
        _write_json(LINKS_PATH, links)
        print("enabled =", links["enabled"])
        return 0

    if args.mark_sent:
        state = _load_json(STATE_PATH, {"orders": {}})
        state.setdefault("orders", {})[args.mark_sent] = {
            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "orderId": args.mark_sent, "status": "sent",
            "note": "手动标记已发送",
        }
        _write_json(STATE_PATH, state)
        print("marked", args.mark_sent)
        return 0

    client = wb.XianyuClient()
    if not client.session_ok():
        print("登录态无效，请先在工作台扫码登录")
        return 2
    service = DeliveryService(client)
    if args.watch:
        service.start(args.interval)
        print("自动发货已启动，Ctrl+C 停止")
        try:
            while True:
                time.sleep(5)
        except KeyboardInterrupt:
            service.stop()
        return 0
    if not args.once:
        parser.print_help()
        return 1
    result = service.poll_once(dry_run=args.dry_run)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
