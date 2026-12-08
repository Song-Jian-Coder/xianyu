#!/usr/bin/env python3
"""只读 IM 观察器：轮询闲鱼会话摘要与消息，记录订单/付款相关事件。

用法：
    py -3.13 scripts/im_watch.py            # 持续观察
    py -3.13 scripts/im_watch.py --once     # 只拉一次

输出：
    data/im_watch.jsonl                     每行一条原始消息 + 解码后的 payload
    控制台                                   新消息摘要

本脚本只调用只读接口（session.sync / user.query），不发送任何消息。
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import serve_workbench as wb  # noqa: E402

DATA_DIR = os.path.join(wb.ROOT, "data")
LOG_PATH = os.path.join(DATA_DIR, "im_watch.jsonl")
SESSION_TYPES = "[1,19,15,32,3,44,51,52,24]"
KEYWORDS = ("付款", "已拍", "待发货", "等待发货", "订单", "发货", "交易")


def decode_payload(message: dict) -> dict | None:
    raw = (((message.get("content") or {}).get("custom") or {}).get("data") or "")
    if not raw:
        return None
    try:
        if isinstance(raw, str):
            return json.loads(base64.b64decode(raw).decode("utf-8"))
    except Exception:  # noqa: BLE001
        pass
    return None


def message_text(message: dict, payload: dict | None) -> str:
    parts: list[str] = []
    ext = message.get("extension") or {}
    for key in ("reminderTitle", "reminderContent", "title", "content"):
        value = ext.get(key)
        if value:
            parts.append(str(value))
    if isinstance(payload, dict):
        text = (payload.get("text") or {}).get("text") if isinstance(payload.get("text"), dict) else None
        if text:
            parts.append(str(text))
        for key in ("title", "content", "desc"):
            value = payload.get(key)
            if isinstance(value, str):
                parts.append(value)
    return " | ".join(dict.fromkeys(parts))


def fetch_sessions(client) -> list[dict]:
    body = client.mtop(
        "mtop.taobao.idlemessage.pc.session.sync",
        {"sessionTypes": SESSION_TYPES, "fetchNum": 30},
        version="3.0", spm_cnt="a21ybx.im.0.0",
        spm_pre="a21ybx.personal.sidebar.1.47136ac2o92NkB",
        log_id="im_watch_sessions",
    )
    return (body.get("data") or {}).get("sessions") or []


def fetch_messages(client, session: dict) -> list[dict]:
    sess = session.get("session") or {}
    sid = sess.get("sessionId")
    stype = sess.get("sessionType") or 1
    if not sid:
        return []
    body = client.mtop(
        "mtop.taobao.idlemessage.pc.user.query",
        {"type": 0, "sessionType": stype, "sessionId": str(sid), "isOwner": True},
        version="4.0", spm_cnt="a21ybx.im.0.0", log_id="im_watch_messages",
    )
    return (body.get("data") or {}).get("messages") or []


def append_log(record: dict) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(LOG_PATH, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def poll_once(client, seen: set[str]) -> int:
    new_count = 0
    sessions = fetch_sessions(client)
    if not sessions:
        print("[watch] 当前没有会话")
    for session in sessions:
        sess = session.get("session") or {}
        sid = str(sess.get("sessionId") or "")
        summary = (session.get("lastMsg") or {}).get("summary")
        if summary:
            print(f"[session] {sid} type={sess.get('sessionType')} · {summary}")
        try:
            messages = fetch_messages(client, session)
        except Exception as exc:  # noqa: BLE001
            print(f"[warn] 拉取会话 {sid} 消息失败：{exc}")
            continue
        for message in messages:
            mid = str(message.get("messageId") or "")
            if not mid or mid in seen:
                continue
            seen.add(mid)
            payload = decode_payload(message)
            text = message_text(message, payload)
            hit = any(word in text for word in KEYWORDS)
            record = {
                "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "sessionId": sid,
                "sessionType": sess.get("sessionType"),
                "summary": summary,
                "keywordHit": hit,
                "message": message,
                "payload": payload,
            }
            append_log(record)
            new_count += 1
            mark = "[PAY?]" if hit else "[msg]"
            print(f"{mark} {mid} sender={message.get('senderUserId')} "
                  f"type={message.get('contentType')} :: {text[:160]}")
    return new_count


def main() -> int:
    parser = argparse.ArgumentParser(description="闲鱼 IM 只读观察器")
    parser.add_argument("--once", action="store_true", help="只拉一次")
    parser.add_argument("--interval", type=float, default=8.0, help="轮询间隔秒")
    args = parser.parse_args()

    client = wb.XianyuClient()
    if not client.session_ok():
        print("登录态无效，请先在闲鱼 Web 重新登录，或启动工作台扫码")
        return 2
    print(f"[watch] 账号 {client.nickname()} 已登录，日志：{LOG_PATH}")
    seen: set[str] = set()
    while True:
        try:
            poll_once(client, seen)
        except Exception as exc:  # noqa: BLE001
            print(f"[error] {type(exc).__name__}: {exc}")
        if args.once:
            break
        time.sleep(max(2.0, args.interval))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
