#!/usr/bin/env python3
"""采集闲鱼用户个人页的商品清单（选品 / 竞品分析用）。

数据来源：
    `mtop.idle.web.xyh.item.list` v1.0（`ItemApi.get_user_items` 单页原语），
    协议记录见 docs/mtop_idle_web_xyh_item_list.md。

登录态：
    该接口实测**不需要登录 Cookie**。首个请求没有有效 _m_h5_tk 时，服务端会返回
    TOKEN_EMPTY 并通过 Set-Cookie 下发新 token，脚本会自动用新 token 重发（token 引导）。
    如果后续平台收紧，再提供完整 Cookie 即可（XIANYU_COOKIE / XIANYU_COOKIE_FILE）。

用法：
    # 探针：只请求第 1 页，确认主页可读、看分组与总数
    python scripts/collect_user_items.py --url "https://www.goofish.com/personal?userId=2221158866011" --probe

    # 全量采集（默认只扫首个分组，通常已包含在售+已售）
    python scripts/collect_user_items.py --user-id 2221158866011

    # 需要区分在售 / 已售出时再遍历全部分组（请求量翻倍）
    python scripts/collect_user_items.py --user-id 2221158866011 --groups all

环境变量（可选，优先级从高到低）：
    XIANYU_COOKIE / XY_COOKIE_STR  完整 Cookie 字符串（含 _m_h5_tk、unb 等）
    XIANYU_COOKIE_FILE             保存 Cookie 的文件路径（支持相对仓库根目录）
    XY_DEVICE_ID                   可选，覆盖自动派生的设备 ID

退出码：
    0 成功  2 未预期错误  3 Cookie 文件/参数问题  4 接口拒绝（登录态失效、token 引导失败等）
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Optional
from urllib.parse import unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

API_NAME = "mtop.idle.web.xyh.item.list"
DEFAULT_PAGE_SIZE = 20
DEFAULT_MAX_PAGES = 300
DEFAULT_MAX_REQUESTS = 500
DEFAULT_DELAY = 1.5
DEFAULT_JITTER = 0.5
DEFAULT_RETRIES = 3
DEFAULT_OUT_DIR = os.path.join(ROOT, "data")

CSV_COLUMNS = (
    "item_id",
    "item_url",
    "title",
    "price",
    "price_text",
    "sold_price",
    "item_status",
    "groups",
    "category_id",
    "pic_url",
    "card_type",
    "collected_at",
)

ITEM_DETAIL_URL_TEMPLATE = "https://www.goofish.com/item?id={0}"
# 平台上部分卡片标题只返回零宽字符，需要清掉
_INVISIBLE_CHARS = "\u200b\u200c\u200d\u200e\u200f\ufeff"

_TOKEN_EXPIRED_MARKERS = (
    "token_exoired",
    "token_expired",
    "fail_sys_session_expired",
    "fail_sys_token_exoired",
    "令牌过期",
    "session过期",
    "session 过期",
)

# mtop 的 token 引导：首个请求没有有效 _m_h5_tk 时返回这个，并通过 Set-Cookie 下发新 token，
# 拿新 token 再发一次即可成功。这不是登录态失效，不能按失败处理。
_TOKEN_BOOTSTRAP_MARKERS = ("fail_sys_token_empty", "令牌为空")
# 平台的查看上限（pageSize>20 或页数超限时出现），应停止翻页而不是重试
_VIEW_LIMIT_MARKERS = ("fail_biz_forbidden", "最大可查看页数", "最大可查看商品数")

# 建议补全的 Cookie 键（匿名模式可全部缺省）
_RECOMMENDED_COOKIE_KEYS = ("_m_h5_tk", "unb", "cookie2")
_MISSING_TOKEN_MARKERS = ("缺少 _m_h5_tk", "m_h5_tk cookie")
# 匿名引导用的占位 token：只要能算出 sign 让服务端回 TOKEN_EMPTY 并下发真 token 即可
BOOTSTRAP_TOKEN = "bootstrap_0"

_COOKIE_HELP = (
    "Cookie 无法使用：{0}\n"
    "可以设置环境变量 XIANYU_COOKIE（或 XIANYU_COOKIE_FILE）提供完整 Cookie；"
    "不提供时脚本也能以匿名模式运行（商品列表接口无需登录态）。"
)


# ---------------------------------------------------------------------------
# 异常
# ---------------------------------------------------------------------------
class CollectError(Exception):
    """采集过程中的可预期错误（接口失败、重试耗尽等）。"""


class CookieError(CollectError):
    """缺少或无法读取登录 Cookie。"""


class TokenExpiredError(CollectError):
    """登录态失效（令牌过期 / Session 过期）。"""


class ViewLimitError(CollectError):
    """平台返回查看上限（FAIL_BIZ_FORBIDDEN），只能保留已拉到部分。"""


class _BudgetExhausted(Exception):
    """内部信号：请求预算已用完。"""


# ---------------------------------------------------------------------------
# 结果模型
# ---------------------------------------------------------------------------
@dataclass
class CollectResult:
    user_id: str
    collected_at: str
    group_mode: str
    groups: list
    group_stats: list
    items: list
    requests: int
    truncated: bool
    skipped_cards: int
    pages: list = field(default_factory=list)
    raw_cards: list = field(default_factory=list)
    view_limit: bool = False


# ---------------------------------------------------------------------------
# 参数与环境解析
# ---------------------------------------------------------------------------
def parse_user_id(text: str) -> Optional[str]:
    """支持裸 userId、完整个人页 URL、`userId=xxx` 片段。"""
    value = (text or "").strip()
    if not value:
        return None
    if value.isdigit():
        return value

    match = re.search(r"[?&]userId=([^&#\s]+)", value)
    if match is None and value.lower().startswith("userid="):
        match = re.match(r"userId=([^&#\s]+)", value, flags=re.IGNORECASE)
    if match:
        candidate = unquote(match.group(1)).strip()
        return candidate or None
    return None


def _parse_env_file(path: str) -> dict:
    values: dict = {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key, val = key.strip(), val.strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                    val = val[1:-1]
                values.setdefault(key, val)
    except OSError:
        pass
    return values


def load_env(root: str = ROOT, environ: Optional[dict] = None) -> dict:
    """读取 .env.local / .env，并用真实环境变量覆盖（只认 XIANYU_ / XY_ 前缀）。"""
    env: dict = {}
    for name in (".env.local", ".env"):
        path = os.path.join(root, name)
        if os.path.exists(path):
            for key, val in _parse_env_file(path).items():
                env.setdefault(key, val)
    for key, val in (environ if environ is not None else os.environ).items():
        if key.startswith("XIANYU_") or key.startswith("XY_"):
            env[key] = val
    return env


def resolve_cookie(env: dict, root: str = ROOT) -> str:
    """读取 Cookie；没有配置时返回空串（走匿名模式），文件读取失败才抛 CookieError。"""
    for key in ("XIANYU_COOKIE", "XY_COOKIE_STR"):
        value = (env.get(key) or "").strip()
        if value:
            return value
    raw_path = (env.get("XIANYU_COOKIE_FILE") or "").strip()
    if raw_path:
        path = raw_path if os.path.isabs(raw_path) else os.path.join(root, raw_path)
        try:
            with open(path, "r", encoding="utf-8-sig") as fh:
                value = fh.read().strip()
        except OSError as exc:
            raise CookieError(_COOKIE_HELP.format("读取文件失败 {0} ({1})".format(path, exc))) from exc
        if value:
            return value
        raise CookieError(_COOKIE_HELP.format("Cookie 文件为空: {0}".format(path)))
    return ""


def parse_cookie_pairs(cookie_str: str) -> dict:
    """容错解析 Cookie 串（不要求 `; ` 分隔，也容忍换行）。"""
    pairs: dict = {}
    for part in re.split(r"[;]", cookie_str or ""):
        part = part.strip()
        if not part or "=" not in part:
            continue
        key, value = part.split("=", 1)
        key, value = key.strip(), value.strip()
        if key:
            pairs[key] = value
    return pairs


def normalize_cookie_str(cookie_str: str) -> str:
    """统一成 `k=v; k=v` 形式，保证库里按 `"; "` 切分的 trans_cookies 能正确解析。"""
    pairs = parse_cookie_pairs(cookie_str)
    if not pairs:
        return (cookie_str or "").strip()
    return "; ".join("{0}={1}".format(key, value) for key, value in pairs.items())


def validate_cookie(cookie_str: str) -> list:
    """返回 Cookie 的提示列表（不抛错：匿名模式下没有 Cookie 也能采集）。"""
    pairs = parse_cookie_pairs(cookie_str)
    warnings = []
    if not pairs:
        if (cookie_str or "").strip():
            warnings.append("Cookie 无法解析（没有 k=v），按匿名模式运行")
        else:
            warnings.append("未提供 Cookie，使用匿名模式（商品列表接口无需登录态）")
        return warnings
    for key in _RECOMMENDED_COOKIE_KEYS:
        if not pairs.get(key):
            warnings.append("Cookie 缺少常用键 {0}（匿名模式可忽略）".format(key))
    return warnings


def ensure_bootstrap_token(cookie_str: str) -> tuple:
    """保证 Cookie 里有 _m_h5_tk（没有就塞占位 token，让首个请求换回真 token）。

    返回 (规范化后的 cookie 字符串, 是否注入占位 token)。
    """
    pairs = parse_cookie_pairs(cookie_str)
    injected = not pairs.get("_m_h5_tk")
    if injected:
        pairs["_m_h5_tk"] = BOOTSTRAP_TOKEN
    return "; ".join("{0}={1}".format(key, value) for key, value in pairs.items()), injected


def is_missing_mtop_token(exc: BaseException) -> bool:
    text = str(exc)
    return any(marker in text for marker in _MISSING_TOKEN_MARKERS)


def is_token_bootstrap(exc: BaseException) -> bool:
    """判是否为 mtop 的 token 引导握手（需要用新下发的 token 重发一次）。"""
    parts = [str(exc)]
    ret = getattr(exc, "ret", None)
    if ret:
        parts.append(str(ret))
    text = " ".join(parts).lower()
    return any(marker in text for marker in _TOKEN_BOOTSTRAP_MARKERS)


def is_view_limit(exc: BaseException) -> bool:
    """判是否为平台的查看上限（pageSize 超限 / 页数超限）。"""
    parts = [str(exc)]
    ret = getattr(exc, "ret", None)
    if ret:
        parts.append(str(ret))
    text = " ".join(parts).lower()
    return any(marker in text for marker in _VIEW_LIMIT_MARKERS)


# ---------------------------------------------------------------------------
# 响应解析
# ---------------------------------------------------------------------------
def payload_data(payload: Any) -> dict:
    if not isinstance(payload, dict):
        return {}
    data = payload.get("data")
    return data if isinstance(data, dict) else {}


def extract_groups(data: dict) -> list:
    groups = (data or {}).get("itemGroupList") or []
    return [group for group in groups if isinstance(group, dict)]


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _clean_text(value: Any) -> str:
    """去掉零宽字符/BOM 再 strip；平台上个别卡片标题只有 \\u200b。"""
    text = _as_text(value)
    for char in _INVISIBLE_CHARS:
        text = text.replace(char, "")
    return text.strip()


def flatten_card(card: Any, collected_at: str = "") -> dict:
    """把 cardList 里的一条卡片摊平成清单行；字段缺失时返回空串而不是抛错。"""
    card = card if isinstance(card, dict) else {}
    card_data = card.get("cardData") or card.get("data") or {}
    if not isinstance(card_data, dict):
        card_data = {}
    detail = card_data.get("detailParams") or {}
    if not isinstance(detail, dict):
        detail = {}
    price_info = card_data.get("priceInfo") or {}
    if not isinstance(price_info, dict):
        price_info = {}
    pic_info = card_data.get("picInfo") or {}
    if not isinstance(pic_info, dict):
        pic_info = {}

    raw_price = price_info.get("price", "")
    if isinstance(raw_price, dict):
        raw_price = raw_price.get("price", "")
    price = _as_text(raw_price)
    pre_text = _as_text(price_info.get("preText"))
    price_text = "{0}{1}".format(pre_text, price) if price else ""

    item_id = _as_text(detail.get("itemId")) or _as_text(card_data.get("id")) or _as_text(
        card.get("itemId")
    )
    title = _clean_text(card_data.get("title")) or _clean_text(detail.get("title"))

    return {
        "item_id": item_id,
        "item_url": ITEM_DETAIL_URL_TEMPLATE.format(item_id) if item_id else "",
        "title": title,
        "price": price,
        "price_text": price_text,
        "sold_price": detail.get("soldPrice", ""),
        "item_status": card_data.get("itemStatus", ""),
        "groups": [],
        "category_id": detail.get("categoryId", card_data.get("categoryId", "")),
        "pic_url": _as_text(pic_info.get("picUrl")) or _as_text(pic_info.get("url")),
        "card_type": card.get("cardType", ""),
        "collected_at": collected_at,
    }


def is_token_expired(exc: BaseException) -> bool:
    parts = [str(exc)]
    for attr in ("ret", "payload"):
        value = getattr(exc, attr, None)
        if value:
            parts.append(str(value))
    text = " ".join(parts).lower()
    return any(marker in text for marker in _TOKEN_EXPIRED_MARKERS)


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# 采集主流程
# ---------------------------------------------------------------------------
def _request(api, user_id, *, page_number, need_group_info, group, next_page_model=None,
             next_page_num=None, page_size, retries, delay, jitter, sleep, counter):
    """发一次列表请求，带重试与登录态失效识别。counter 是可变 dict（记录请求次数）。"""
    kwargs = {
        "page_number": page_number,
        "page_size": page_size,
        "need_group_info": need_group_info,
        "group_name": (group or {}).get("groupName"),
        "group_id": (group or {}).get("groupId"),
        "default_group": (group or {}).get("defaultGroup"),
        "group_sort_id": (group or {}).get("groupSortId"),
        "filter_panel_group_id": (group or {}).get("filterPanelGroupId"),
        "next_page_model": next_page_model,
        "next_page_num": next_page_num,
    }
    for attempt in range(retries + 1):
        if counter["budget"] is not None and counter["requests"] >= counter["budget"]:
            raise _BudgetExhausted()
        if counter["requests"] > 0 and attempt == 0:
            sleep(delay + random.uniform(0, jitter))
        counter["requests"] += 1
        try:
            return api.get_user_items(user_id=user_id, **kwargs)
        except Exception as exc:  # noqa: BLE001 - 需要把所有接口异常分类处理
            if is_token_bootstrap(exc):
                # 服务端刚通过 Set-Cookie 下发了新 token（Session 已自动更新），立刻重发
                if attempt >= retries:
                    raise CollectError(
                        "mtop token 引导失败：连续 {0} 次返回 TOKEN_EMPTY，"
                        "可能需要降低频率或提供完整 Cookie。".format(retries + 1)
                    ) from exc
                sleep(0.2)
                continue
            if is_missing_mtop_token(exc):
                raise CookieError(
                    "mtop 签名失败：Cookie 里没有可用的 _m_h5_tk，请重新导出完整 Cookie。"
                    "原始错误：{0}".format(exc)
                ) from exc
            if is_view_limit(exc):
                raise ViewLimitError("平台返回查看上限：{0}".format(exc)) from exc
            if is_token_expired(exc):
                raise TokenExpiredError(
                    "登录态失效（令牌/Session 过期），请重新导出 Cookie 后重试：{0}".format(exc)
                ) from exc
            if attempt >= retries:
                raise CollectError(
                    "列表请求失败（已重试 {0} 次）：{1}".format(retries, exc)
                ) from exc
            sleep(max(delay, 0.5) * (2 ** attempt))


def collect(
    api,
    user_id,
    *,
    page_size: int = DEFAULT_PAGE_SIZE,
    group_mode: str = "default",
    max_pages: int = DEFAULT_MAX_PAGES,
    max_requests: int = DEFAULT_MAX_REQUESTS,
    delay: float = DEFAULT_DELAY,
    jitter: float = DEFAULT_JITTER,
    retries: int = DEFAULT_RETRIES,
    sleep: Callable[[float], Any] = time.sleep,
    log: Optional[Callable[[str], Any]] = None,
) -> CollectResult:
    """按分组翻页采集某个 userId 的商品清单，按 itemId 去重。"""
    say = log or (lambda _msg: None)
    counter = {"requests": 0, "budget": max_requests}
    state = {"truncated": False, "view_limit": False}
    collected_at = _now_iso()
    pages: list = []
    raw_cards: list = []
    rows: dict = {}
    group_stats: list = []
    skipped = {"count": 0}

    def safe_call(**kwargs):
        try:
            return _request(
                api,
                user_id,
                page_size=page_size,
                retries=retries,
                delay=delay,
                jitter=jitter,
                sleep=sleep,
                counter=counter,
                **kwargs,
            )
        except _BudgetExhausted:
            state["truncated"] = True
            return None
        except ViewLimitError as exc:
            state["truncated"] = True
            state["view_limit"] = True
            if not pages:
                # 第 1 页就被限，说明参数或匿名访问被封，直接向上报错
                raise
            say("  [上限] 平台返回查看上限，保留已拉到部分：{0}".format(exc))
            return None

    def record(group_stats_row, data, page_number, group_name):
        cards = data.get("cardList") or []
        raw_cards.extend(cards)
        for card in cards:
            row = flatten_card(card, collected_at)
            if not row["item_id"]:
                skipped["count"] += 1
                continue
            existing = rows.get(row["item_id"])
            if existing is None:
                row["groups"] = [group_name] if group_name else []
                rows[row["item_id"]] = row
            elif group_name and group_name not in existing["groups"]:
                existing["groups"].append(group_name)
        group_stats_row["scanned"] += len(cards)
        group_stats_row["pages"] += 1
        pages.append({"group": group_name, "pageNumber": page_number, "count": len(cards)})

    def scan_continuation(group, group_stats_row, data, page_number, group_name):
        while data.get("nextPage"):
            next_page_number = page_number + 1
            if next_page_number > max_pages:
                state["truncated"] = True
                say("  [上限] 分组 {0} 已达 max_pages={1}，停止翻页".format(
                    group_stats_row["name"], max_pages))
                break
            payload = safe_call(
                page_number=next_page_number,
                need_group_info=False,
                group=group,
                next_page_model=data.get("nextPageModel"),
                next_page_num=data.get("nextPageNum"),
            )
            if payload is None:
                break
            page_number = next_page_number
            data = payload_data(payload)
            record(group_stats_row, data, page_number, group_name)
        return page_number

    # 第 1 次请求同时承担「分组探测」与「首分组第 1 页」
    first_payload = safe_call(page_number=1, need_group_info=True, group=None)
    if first_payload is None:
        raise CollectError("第 1 页请求未发出（请求预算过小），无法开始采集")
    first_data = payload_data(first_payload)
    groups = extract_groups(first_data)
    primary = dict(groups[0]) if groups else {}

    primary_stats = {
        "name": primary.get("groupName") or "默认分组",
        "groupId": primary.get("groupId"),
        "itemNumber": primary.get("itemNumber"),
        "groupType": primary.get("groupType"),
        "scanned": 0,
        "pages": 0,
    }
    record(primary_stats, first_data, 1, primary_stats["name"] if groups else None)
    say("  [1] 分组 {0} 第 1 页：{1} 条{2}".format(
        primary_stats["name"], len(first_data.get("cardList") or []),
        "（nextPage=True）" if first_data.get("nextPage") else ""))
    scan_continuation(primary, primary_stats, first_data, 1,
                      primary_stats["name"] if groups else None)
    group_stats.append(primary_stats)

    if group_mode == "all":
        for index, group in enumerate(groups[1:], start=2):
            stats_row = {
                "name": group.get("groupName") or "分组{0}".format(index),
                "groupId": group.get("groupId"),
                "itemNumber": group.get("itemNumber"),
                "groupType": group.get("groupType"),
                "scanned": 0,
                "pages": 0,
            }
            payload = safe_call(page_number=1, need_group_info=False, group=group)
            if payload is None:
                group_stats.append(stats_row)
                break
            data = payload_data(payload)
            record(stats_row, data, 1, stats_row["name"])
            say("  [{0}] 分组 {1} 第 1 页：{2} 条".format(
                index, stats_row["name"], len(data.get("cardList") or [])))
            scan_continuation(group, stats_row, data, 1, stats_row["name"])
            group_stats.append(stats_row)

    return CollectResult(
        user_id=str(user_id),
        collected_at=collected_at,
        group_mode=group_mode,
        groups=groups,
        group_stats=group_stats,
        items=list(rows.values()),
        requests=counter["requests"],
        truncated=state["truncated"],
        skipped_cards=skipped["count"],
        pages=pages,
        raw_cards=raw_cards,
        view_limit=state["view_limit"],
    )


def probe(
    api,
    *,
    user_id: str,
    page_size: int = DEFAULT_PAGE_SIZE,
    retries: int = 1,
    delay: float = 0.0,
    jitter: float = 0.0,
    sleep: Callable[[float], Any] = time.sleep,
) -> dict:
    """只请求第 1 页，用于确认他人主页是否可读、有哪些分组、总数多少。"""
    attempt = 0
    while True:
        try:
            payload = api.get_user_items(
                user_id=user_id,
                page_number=1,
                page_size=page_size,
                need_group_info=True,
            )
            break
        except Exception as exc:  # noqa: BLE001
            if is_token_bootstrap(exc):
                if attempt >= retries:
                    raise CollectError(
                        "mtop token 引导失败：连续 {0} 次返回 TOKEN_EMPTY。".format(retries + 1)
                    ) from exc
                attempt += 1
                sleep(0.2)
                continue
            if is_missing_mtop_token(exc):
                raise CookieError(
                    "mtop 签名失败：Cookie 里没有可用的 _m_h5_tk，请重新导出完整 Cookie。"
                    "原始错误：{0}".format(exc)
                ) from exc
            if is_view_limit(exc):
                raise ViewLimitError(
                    "平台返回查看上限（pageSize 最大 20，页数也可能受限）：{0}".format(exc)
                ) from exc
            if is_token_expired(exc):
                raise TokenExpiredError(
                    "登录态失效（令牌/Session 过期），请重新导出 Cookie 后重试：{0}".format(exc)
                ) from exc
            if attempt >= retries:
                raise CollectError("探针请求失败：{0}".format(exc)) from exc
            attempt += 1
            sleep(max(delay, 0.5) * (2 ** attempt))

    data = payload_data(payload)
    cards = data.get("cardList") or []
    return {
        "userId": str(user_id),
        "totalCount": data.get("totalCount"),
        "groups": extract_groups(data),
        "cardCount": len(cards),
        "nextPage": bool(data.get("nextPage")),
        "sampleCard": cards[0] if cards else None,
    }


def summarize(result: CollectResult) -> dict:
    warnings: list = []
    for stats_row in result.group_stats:
        declared = stats_row.get("itemNumber")
        if declared is not None and declared != stats_row.get("scanned"):
            warnings.append(
                "分组 {0} 声明 {1} 条，实际拉到 {2} 条".format(
                    stats_row["name"], declared, stats_row.get("scanned")))
    if result.skipped_cards:
        warnings.append("有 {0} 条卡片缺少 itemId，已跳过".format(result.skipped_cards))
    if result.view_limit:
        warnings.append("平台返回查看上限（FAIL_BIZ_FORBIDDEN），已保存拉到部分")
    if result.truncated and not result.view_limit:
        warnings.append("触发 max_pages / max_requests 上限，结果可能不完整")
    primary = result.group_stats[0] if result.group_stats else {}
    declared_total = primary.get("itemNumber")
    if declared_total is not None and len(result.items) != declared_total:
        warnings.append(
            "去重后 {0} 条与首分组声明总数 {1} 不一致".format(len(result.items), declared_total))
    return {"unique": len(result.items), "warnings": warnings}


# ---------------------------------------------------------------------------
# 落盘
# ---------------------------------------------------------------------------
def build_output_paths(out_dir: str, user_id: str, stamp: Optional[str] = None) -> dict:
    stamp = stamp or datetime.now().strftime("%Y%m%d_%H%M%S")
    base = "user_items_{0}_{1}".format(user_id, stamp)
    return {
        "json": os.path.join(out_dir, base + ".json"),
        "csv": os.path.join(out_dir, base + ".csv"),
    }


def _ensure_parent(path: str) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)


def write_csv(path: str, rows: list) -> str:
    _ensure_parent(path)
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(CSV_COLUMNS), extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            out = {column: row.get(column, "") for column in CSV_COLUMNS}
            groups = out.get("groups") or []
            out["groups"] = "|".join(groups) if isinstance(groups, list) else _as_text(groups)
            writer.writerow(out)
    return path


def write_json(path: str, payload: Any) -> str:
    _ensure_parent(path)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    return path


def build_json_payload(result: CollectResult) -> dict:
    return {
        "api": API_NAME,
        "userId": result.user_id,
        "collectedAt": result.collected_at,
        "groupMode": result.group_mode,
        "summary": summarize(result),
        "itemGroupList": result.groups,
        "groupStats": result.group_stats,
        "pages": result.pages,
        "items": result.items,
        "cardList": result.raw_cards,
        "requests": result.requests,
        "truncated": result.truncated,
        "viewLimit": result.view_limit,
        "skippedCards": result.skipped_cards,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _parse_args(argv: Optional[list] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="采集闲鱼用户个人页商品清单（mtop.idle.web.xyh.item.list）",
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--user-id", dest="user_id", help="目标 userId，如 2221158866011")
    target.add_argument("--url", help="闲鱼个人页 URL，自动解析 userId")

    parser.add_argument("--probe", action="store_true", help="只请求第 1 页做探针，不写文件")
    parser.add_argument("--groups", dest="group_mode", choices=["all", "default"], default="default",
                        help="default=只扫首个分组（综合/全部，通常已包含在售+已售，请求最少）；"
                             "all=再遍历其余分组（可区分在售/已售，但请求翻倍）")
    parser.add_argument("--page-size", type=int, default=DEFAULT_PAGE_SIZE)
    parser.add_argument("--max-pages", type=int, default=DEFAULT_MAX_PAGES,
                        help="每个分组的翻页上限（安全阀）")
    parser.add_argument("--max-requests", type=int, default=DEFAULT_MAX_REQUESTS,
                        help="整次采集的请求总数上限（安全阀）")
    parser.add_argument("--delay", type=float, default=DEFAULT_DELAY, help="翻页间隔秒数")
    parser.add_argument("--jitter", type=float, default=DEFAULT_JITTER, help="间隔随机抖动秒数")
    parser.add_argument("--retries", type=int, default=DEFAULT_RETRIES, help="单页失败重试次数")
    parser.add_argument("--out-dir", default=None, help="输出目录，默认 <仓库根>/data")
    parser.add_argument("--cookie", default=None, help="直接传 Cookie（不推荐，建议用环境变量）")
    parser.add_argument("--cookie-file", default=None, help="Cookie 文件路径")
    parser.add_argument("--quiet", action="store_true", help="只输出结果摘要")
    return parser.parse_args(argv)


def _load_pyxianyu():
    """延迟导入：让纯函数单测不依赖第三方包。"""
    from pyxianyu.utils.xianyu_utils import generate_device_id, trans_cookies
    from pyxianyu.xianyu_apis import XianyuApis

    return trans_cookies, generate_device_id, XianyuApis


def _print_probe(probe_result: dict) -> None:
    groups = probe_result.get("groups") or []
    print("探针结果：userId={0}  totalCount={1}  首页 {2} 条  nextPage={3}".format(
        probe_result.get("userId"),
        probe_result.get("totalCount"),
        probe_result.get("cardCount"),
        probe_result.get("nextPage"),
    ))
    if groups:
        print("分组（共 {0} 个）：".format(len(groups)))
        for group in groups:
            print("  - {0}  itemNumber={1}  groupId={2}  groupType={3}".format(
                group.get("groupName"), group.get("itemNumber"),
                group.get("groupId"), group.get("groupType")))
    else:
        print("未返回 itemGroupList：将退化为只扫描默认分组。")
    sample = probe_result.get("sampleCard")
    if isinstance(sample, dict):
        card_data = sample.get("cardData") or {}
        keys = sorted(card_data.keys()) if isinstance(card_data, dict) else []
        print("样例卡片 cardData 字段：{0}".format(", ".join(keys) or "（无）"))
    else:
        print("首页没有商品卡片：该主页可能已无在售商品，或接口对他人主页不返回数据。")


def _print_summary(result: CollectResult, summary: dict, json_path: str, csv_path: str,
                   elapsed: float) -> None:
    print()
    print("采集完成：userId={0}  去重后 {1} 条  请求 {2} 次  耗时 {3:.1f}s".format(
        result.user_id, summary["unique"], result.requests, elapsed))
    for stats_row in result.group_stats:
        print("  - {0}: 声明 {1} 条 / 实际 {2} 条 / {3} 页".format(
            stats_row["name"], stats_row.get("itemNumber"), stats_row.get("scanned"),
            stats_row.get("pages")))
    if summary["warnings"]:
        print("警告：")
        for warning in summary["warnings"]:
            print("  ! {0}".format(warning))
    print("已写入：")
    print("  JSON（含原始 cardList）: {0}".format(json_path))
    print("  CSV （清单，可直接用 Excel 打开）: {0}".format(csv_path))


def _configure_stdio() -> None:
    """Windows GBK 控制台遇到零宽字符等会 UnicodeEncodeError，这里只把不可编码字符替换掉。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(errors="replace")
        except Exception:  # noqa: BLE001 - 调整失败不影响主流程
            pass


def main(argv: Optional[list] = None) -> int:
    _configure_stdio()
    args = _parse_args(argv)
    env = load_env(ROOT)
    if args.cookie:
        env["XIANYU_COOKIE"] = args.cookie
    if args.cookie_file:
        env["XIANYU_COOKIE_FILE"] = args.cookie_file

    user_id = parse_user_id(args.url or args.user_id or "")
    if not user_id:
        print("无法从 --url / --user-id 解析出 userId，请直接传数字 ID。", file=sys.stderr)
        return 3

    try:
        raw_cookie = resolve_cookie(env, ROOT)
    except CookieError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    cookie_warnings = validate_cookie(raw_cookie)
    cookie_str, injected_bootstrap = ensure_bootstrap_token(raw_cookie)
    if not args.quiet:
        for warning in cookie_warnings:
            print("提示：{0}".format(warning), file=sys.stderr)
        if injected_bootstrap:
            print("提示：未提供 _m_h5_tk，启用匿名 token 引导（首个请求只用于换取 token）。",
                  file=sys.stderr)

    log = (lambda _msg: None) if args.quiet else (lambda msg: print(msg, flush=True))
    started = time.monotonic()

    try:
        trans_cookies, generate_device_id, XianyuApis = _load_pyxianyu()
        cookies = trans_cookies(cookie_str)
        device_id = (env.get("XY_DEVICE_ID") or "").strip() or generate_device_id(
            cookies.get("unb") or user_id
        )
        api = XianyuApis(cookies, device_id)

        if args.probe:
            print("探针：请求 {0} 第 1 页 …".format(API_NAME))
            probe_result = probe(
                api,
                user_id=user_id,
                page_size=args.page_size,
                retries=args.retries,
                delay=args.delay,
                jitter=args.jitter,
            )
            _print_probe(probe_result)
            return 0

        out_dir = args.out_dir or DEFAULT_OUT_DIR
        print("开始采集 userId={0}（分组模式={1}，间隔 {2}s，上限 {3} 页/组、{4} 请求）".format(
            user_id, args.group_mode, args.delay, args.max_pages, args.max_requests))
        result = collect(
            api,
            user_id,
            page_size=args.page_size,
            group_mode=args.group_mode,
            max_pages=args.max_pages,
            max_requests=args.max_requests,
            delay=args.delay,
            jitter=args.jitter,
            retries=args.retries,
            log=log,
        )
    except TokenExpiredError as exc:
        print(str(exc), file=sys.stderr)
        return 4
    except CookieError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    except CollectError as exc:
        print("采集失败：{0}".format(exc), file=sys.stderr)
        return 4
    except ModuleNotFoundError as exc:
        print("缺少依赖或未安装本包：{0}\n请先 `pip install -e .` 或设置 PYTHONPATH=src。".format(exc),
              file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n已中断。", file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001 - 顶层兜底，避免堆栈直接打断
        print("未预期错误：{0}: {1}".format(type(exc).__name__, exc), file=sys.stderr)
        return 2

    summary = summarize(result)
    paths = build_output_paths(out_dir, user_id)
    try:
        write_json(paths["json"], build_json_payload(result))
        write_csv(paths["csv"], result.items)
    except OSError as exc:
        print("写文件失败：{0}".format(exc), file=sys.stderr)
        return 2

    _print_summary(result, summary, paths["json"], paths["csv"], time.monotonic() - started)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
