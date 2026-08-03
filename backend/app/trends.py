import csv
import io
import ipaddress
import re
import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup, UnicodeDammit
from sqlmodel import Session, select

from .config import get_settings
from .models import TrendSnapshot
from .schemas import TrendItem
from .trend_adapters import parse_with_adapter
from .utils import json_dumps, safe_json_loads, top_keywords


PARSER_VERSION = "rank-adapter-v2"


TREND_SOURCES: Dict[str, Dict[str, str]] = {
    # 起点系（阅文集团）
    "qidian_newsign": {
        "platform": "起点中文网",
        "channel": "新书签约榜",
        "url": get_settings().qidian_newsign_url,
    },
    "qidian_rank": {
        "platform": "起点中文网",
        "channel": "总榜",
        "url": "https://www.qidian.com/rank/",
    },
    "qidian_yuepiao": {
        "platform": "起点中文网",
        "channel": "月票榜",
        "url": "https://www.qidian.com/rank/yuepiao",
    },
    "qidian_hotsales": {
        "platform": "起点中文网",
        "channel": "畅销榜",
        "url": "https://www.qidian.com/rank/hotsales",
    },

    # 纵横系
    "zongheng": {
        "platform": "纵横中文网",
        "channel": "总榜",
        "url": "https://www.zongheng.com/rank.html",
    },
    "zongheng_yuepiao": {
        "platform": "纵横中文网",
        "channel": "月票榜",
        "url": "https://www.zongheng.com/rank/details/2.html",
    },

    # 17K
    "17k": {
        "platform": "17K小说网",
        "channel": "总榜",
        "url": "https://www.17k.com/top/",
    },
    "17k_yuepiao": {
        "platform": "17K小说网",
        "channel": "月票榜",
        "url": "https://www.17k.com/rank/",
    },

    # 字节系
    "fanqie": {
        "platform": "番茄小说",
        "channel": "热门榜",
        "url": "https://fanqienovel.com/rank",
    },

    # 刺猬猫（轻小说）
    "ciweimao": {
        "platform": "刺猬猫",
        "channel": "总榜",
        "url": "https://www.ciweimao.com/rank-index",
    },

    # 晋江文学城
    "jinjiang": {
        "platform": "晋江文学城",
        "channel": "积分榜",
        "url": "http://www.jjwxc.net/topten.php?orderstr=5",
    },
    "jinjiang_yuepiao": {
        "platform": "晋江文学城",
        "channel": "月票榜",
        "url": "http://www.jjwxc.net/topten.php?orderstr=4",
    },

    # 掌阅文学
    "zhangread": {
        "platform": "掌阅文学",
        "channel": "热门榜",
        "url": "https://www.ireader.com/rank",
    },

    # 七猫小说
    "qimao": {
        "platform": "七猫小说",
        "channel": "热门榜",
        "url": "https://www.qimao.com/rank/",
    },

    # 飞卢小说网
    "feilu": {
        "platform": "飞卢小说网",
        "channel": "总榜",
        "url": "https://b.faloo.com/l/0/1.html",
    },

    # 长佩文学
    "changpei": {
        "platform": "长佩文学",
        "channel": "积分榜",
        "url": "https://www.gongzicp.com/rank/1/",
    },

    # 话本小说
    "huaben": {
        "platform": "话本小说",
        "channel": "热门榜",
        "url": "https://www.ihuaben.com/rank",
    },

    # 红袖读书
    "hongxiu": {
        "platform": "红袖读书",
        "channel": "总榜",
        "url": "https://www.hongxiu.com/rank/",
    },

    # 云起书院
    "yunqi": {
        "platform": "云起书院",
        "channel": "总榜",
        "url": "https://www.yunqi.com/rank/",
    },

    # 潇湘书院
    "xxsy": {
        "platform": "潇湘书院",
        "channel": "总榜",
        "url": "https://www.xxsy.net/rank/",
    },

    # 汤圆创作
    "tangyuan": {
        "platform": "汤圆创作",
        "channel": "热门榜",
        "url": "https://www.tangyuan.com/rank",
    },

    # 磨铁中文网
    "motie": {
        "platform": "磨铁中文网",
        "channel": "总榜",
        "url": "https://www.motie.com/rank",
    },
}


CATEGORY_RULES: List[tuple[str, tuple[str, ...]]] = [
    ("仙侠", ("仙侠", "修仙", "仙途", "飞升", "灵根", "宗门", "仙帝", "问道")),
    ("玄幻", ("玄幻", "武道", "异界", "神魔", "万界", "斗罗", "斗破", "龙族")),
    ("悬疑", ("悬疑", "推理", "探案", "诡异", "规则怪谈", "刑侦", "谜案", "凶案")),
    ("科幻", ("科幻", "末世", "星际", "机甲", "赛博", "废土", "进化")),
    ("历史", ("历史", "朝堂", "权谋", "三国", "大唐", "大明", "争霸", "架空历史")),
    ("游戏", ("游戏", "电竞", "网游", "玩家", "副本")),
    ("轻小说", ("轻小说", "二次元", "综漫", "日常", "学院")),
    ("都市", ("都市", "职场", "神医", "赘婿", "鉴宝", "娱乐圈", "商战")),
    ("言情", ("言情", "现言", "古言", "甜宠", "婚恋", "豪门", "总裁", "先婚后爱", "宫斗")),
    ("现实", ("现实", "年代", "种田", "乡村", "家长里短")),
    ("同人", ("同人", "衍生", "影视世界")),
]


PLATFORM_CATEGORY_FALLBACKS = {
    "刺猬猫": "轻小说",
    "晋江文学城": "女频综合",
    "红袖读书": "女频综合",
    "云起书院": "女频综合",
    "潇湘书院": "女频综合",
    "长佩文学": "女频综合",
    "起点中文网": "男频综合",
    "纵横中文网": "男频综合",
    "17K小说网": "男频综合",
    "飞卢小说网": "男频综合",
}


def _repair_metadata_text(value: Any) -> str:
    text = " ".join(str(value or "").split()).strip()
    if not text:
        return ""
    if "\ufffd" in text or "ï¿½" in text:
        return ""
    try:
        repaired = text.encode("latin1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        repaired = ""
    if repaired and len(re.findall(r"[\u3400-\u9fff]", repaired)) > len(re.findall(r"[\u3400-\u9fff]", text)):
        return repaired
    return text


def infer_item_category(item: TrendItem) -> tuple[str, str]:
    existing = _repair_metadata_text(item.category)
    existing_source = str(item.category_source or "").strip()
    preserved_source = existing_source if existing_source in {"parser", "heuristic", "platform_fallback"} else "parser"
    existing_text = " ".join([existing, *[_repair_metadata_text(tag) for tag in item.tags]])
    for category, keywords in CATEGORY_RULES:
        if any(keyword in existing_text for keyword in keywords):
            return category, preserved_source
    if existing and len(existing) <= 20:
        return existing, preserved_source

    evidence = " ".join(
        [
            _repair_metadata_text(item.title),
            _repair_metadata_text(item.intro),
            *[_repair_metadata_text(tag) for tag in item.tags],
        ]
    )
    for category, keywords in CATEGORY_RULES:
        if any(keyword in evidence for keyword in keywords):
            return category, "heuristic"
    platform = _repair_metadata_text(item.platform)
    for platform_name, category in PLATFORM_CATEGORY_FALLBACKS.items():
        if platform_name in platform:
            return category, "platform_fallback"
    return "", "missing"


def normalize_trend_item(item: TrendItem) -> TrendItem:
    item.title = _repair_metadata_text(item.title)
    item.author = _repair_metadata_text(item.author)
    item.intro = _repair_metadata_text(item.intro)
    item.tags = [value for value in (_repair_metadata_text(tag) for tag in item.tags) if value][:8]
    item.category, item.category_source = infer_item_category(item)
    flags = [str(flag) for flag in item.quality_flags if str(flag).strip()]
    if item.category_source in {"heuristic", "platform_fallback"}:
        flags.append("category_inferred")
    if not item.intro:
        flags.append("missing_intro")
    if not item.heat:
        flags.append("missing_heat")
    item.quality_flags = list(dict.fromkeys(flags))
    return item


def normalized_trend_items(items: List[Any]) -> List[TrendItem]:
    normalized: List[TrendItem] = []
    for raw in items:
        try:
            item = raw if isinstance(raw, TrendItem) else TrendItem.model_validate(raw)
        except (TypeError, ValueError):
            continue
        item = normalize_trend_item(item)
        if is_valid_trend_payload(item.model_dump()):
            normalized.append(item)
    return normalized


def _decode_html_response(response: httpx.Response) -> str:
    content = bytes(response.content or b"")
    if not content:
        return ""
    declared = str(response.encoding or "").strip().lower()
    known = [] if declared in {"", "ascii", "iso-8859-1"} else [declared]
    decoded = UnicodeDammit(content, known_definite_encodings=known, is_html=True).unicode_markup
    return str(decoded or response.text)


async def fetch_qidian_newsign() -> List[TrendItem]:
    settings = get_settings()
    source_url = validate_trend_url("qidian_newsign", settings.qidian_newsign_url)
    html = await _fetch_static_html("qidian_newsign", source_url)
    items = parse_qidian_rank(html, settings.qidian_newsign_url)
    if not items:
        raise RuntimeError("未能从榜单页解析到公开元数据，可使用 CSV/手动导入。")
    return items


async def fetch_rank_metadata(
    source: str = "qidian_newsign",
    url: Optional[str] = None,
    dynamic: bool = True,
) -> List[TrendItem]:
    items, _ = await fetch_rank_metadata_with_meta(source, url, dynamic=dynamic)
    return items


async def fetch_rank_metadata_with_meta(
    source: str = "qidian_newsign",
    url: Optional[str] = None,
    dynamic: bool = True,
) -> tuple[List[TrendItem], Dict[str, Any]]:
    source_url = validate_trend_url(source, url or _default_rank_url(source))
    settings = get_settings()
    html = ""
    fetch_method = "httpx"
    html = await _fetch_static_html(source, source_url)
    items = _parse_source_html(source, source_url, html)
    if not items and dynamic and settings.trend_dynamic_enabled:
        dynamic_html = await _fetch_dynamic_html(source_url)
        if dynamic_html:
            fetch_method = "dynamic"
            html = dynamic_html
            items = _parse_source_html(source, source_url, html)
    if not items:
        raise RuntimeError("未能解析到公开榜单元数据，可使用 CSV 或手动样本导入。")
    _stamp_items(items, source, source_url)
    archive_path = _archive_trend_html(source, source_url, html) if settings.trend_archive_raw else ""
    return items, {
        "url": source_url,
        "fetch_method": fetch_method,
        "parser_version": PARSER_VERSION,
        "archive_path": archive_path,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }


def validate_trend_url(source: str, url: str) -> str:
    meta = TREND_SOURCES.get(source)
    if not meta:
        raise ValueError(f"不支持的趋势来源：{source}")
    target = urlparse(str(url or "").strip())
    expected = urlparse(str(meta.get("url") or ""))
    if target.scheme not in {"http", "https"} or not target.hostname:
        raise ValueError("趋势地址必须是公开的 HTTP/HTTPS URL。")
    if target.username or target.password:
        raise ValueError("趋势地址不允许包含 URL 凭据。")
    host = target.hostname.lower().rstrip(".")
    expected_host = (expected.hostname or "").lower().rstrip(".")
    expected_root = expected_host[4:] if expected_host.startswith("www.") else expected_host
    if not expected_root or (host != expected_root and not host.endswith(f".{expected_root}")):
        raise ValueError(f"趋势来源 {source} 只允许访问 {expected_host}。")
    try:
        address = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        address = None
    if address and (address.is_private or address.is_loopback or address.is_link_local or address.is_reserved):
        raise ValueError("趋势地址不能指向私有或本机网络。")
    return target.geturl()


async def _fetch_static_html(source: str, url: str) -> str:
    settings = get_settings()
    headers = {
        "User-Agent": "Mozilla/5.0 WriteFast/1.0 metadata research",
        "Accept-Language": "zh-CN,zh;q=0.9",
    }
    current = validate_trend_url(source, url)
    async with httpx.AsyncClient(
        timeout=settings.trend_request_timeout_seconds,
        follow_redirects=False,
        headers=headers,
    ) as client:
        for _ in range(5):
            response = await client.get(current)
            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("location", "")
                if not location:
                    response.raise_for_status()
                current = validate_trend_url(source, urljoin(current, location))
                continue
            response.raise_for_status()
            return _decode_html_response(response)
    raise RuntimeError("趋势地址重定向次数过多。")


def _parse_source_html(source: str, source_url: str, html: str) -> List[TrendItem]:
    if "qidian.com" in source_url:
        items = parse_qidian_rank(html, source_url)
    else:
        items = parse_with_adapter(source, html, source_url)
        if not items:
            items = parse_generic_rank(html, source_url)
    return items


async def _fetch_dynamic_html(url: str) -> str:
    try:
        from crawl4ai import AsyncWebCrawler  # type: ignore

        async with AsyncWebCrawler() as crawler:
            result = await crawler.arun(url=url)
        return str(getattr(result, "html", "") or getattr(result, "raw_html", "") or "")
    except Exception:
        return ""


def _archive_trend_html(source: str, url: str, html: str) -> str:
    if not html:
        return ""
    settings = get_settings()
    target_dir = settings.trends_dir / "raw"
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_source = re.sub(r"[^a-zA-Z0-9_-]+", "_", source)[:80] or "source"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = target_dir / f"{stamp}_{safe_source}.html"
    try:
        target.write_text(html, encoding="utf-8")
        return str(target)
    except OSError:
        return ""


async def fetch_multi_rank_metadata(
    sources: Optional[List[str]] = None,
    per_source_limit: int = 25,
    include_seed_fallback: bool = False,
    dynamic: bool = True,
) -> Dict[str, Any]:
    """
    多平台并发爬取（优化版）

    改进:
    - 异步并发处理（原本已实现）
    - 支持更多平台
    - 数据丰富化（字数、更新频率等）
    - 错误处理和降级策略
    """
    # 扩展平台列表
    selected = sources or [
        "qidian_newsign",
        "qidian_rank",
        "zongheng",
        "17k",
        "fanqie",
        "ciweimao",
        # 未来可扩展: "jinjiang", "zhangread", "qimao", "feilu"
    ]

    tasks = [fetch_rank_metadata_with_meta(source, dynamic=dynamic) for source in selected]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    items: List[TrendItem] = []
    status: List[Dict[str, Any]] = []
    seen_titles = set()

    for source, result in zip(selected, results):
        meta = _source_meta(source)
        if isinstance(result, Exception):
            status.append(
                {
                    "source": source,
                    "platform": meta["platform"],
                    "channel": meta["channel"],
                    "ok": False,
                    "count": 0,
                    "message": str(result),
                    "data_kind": "failed",
                }
            )
            continue
        parsed_items, fetch_meta = result
        limited = parsed_items[:per_source_limit]
        added = 0
        for item in limited:
            key = f"{item.platform}|{re.sub(r'\s+', '', item.title)}"
            if key in seen_titles:
                continue
            seen_titles.add(key)
            items.append(item)
            added += 1
        status.append(
            {
                "source": source,
                "platform": meta["platform"],
                "channel": meta["channel"],
                "ok": True,
                "count": added,
                "message": "ok",
                "data_kind": "live",
                "provenance": fetch_meta,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )

    if include_seed_fallback and len(items) < max(24, len(selected) * 6):
        seed_items = seeded_trend_items()
        for item in seed_items:
            key = f"{item.platform}|{re.sub(r'\s+', '', item.title)}"
            if key in seen_titles:
                continue
            seen_titles.add(key)
            items.append(item)
        status.append(
            {
                "source": "seed_market_patterns",
                "platform": "内置趋势样本",
                "channel": "补全样本",
                "ok": True,
                "count": len(seed_items),
                "message": "公开抓取样本不足，已补入内置多平台样本。",
                "data_kind": "sample",
                "provenance": {"origin": "built_in_sample", "explicitly_requested": True},
            }
        )

    return {"items": items, "status": status}


def _default_rank_url(source: str) -> str:
    return TREND_SOURCES.get(source, {}).get("url", source)


def _source_meta(source: str, url: str = "") -> Dict[str, str]:
    if source in TREND_SOURCES:
        return TREND_SOURCES[source]
    host = re.sub(r"^https?://", "", url or source).split("/")[0]
    return {"platform": host or source or "自定义来源", "channel": "自定义榜单", "url": url or source}


def _stamp_items(items: List[TrendItem], source: str, url: str = "") -> None:
    meta = _source_meta(source, url)
    for item in items:
        item.platform = item.platform or meta["platform"]
        item.source = item.source or source
        item.channel = item.channel or meta["channel"]
        normalize_trend_item(item)


def parse_qidian_rank(html: str, base_url: str = "") -> List[TrendItem]:
    soup = BeautifulSoup(html, "lxml")
    results: List[TrendItem] = []
    candidates = soup.select(".book-mid-info, .book-info, li")
    seen = set()
    for node in candidates:
        link = node.select_one("h2 a, h3 a, a.name, a[href*='book.qidian.com/info']")
        if not link:
            continue
        title = link.get_text(strip=True)
        if not title or title in seen:
            continue
        seen.add(title)
        author_node = node.select_one(".author a, a.name, a[href*='author']")
        intro_node = node.select_one(".intro, p.intro")
        category_nodes = node.select(".author a, .tag a, .go-sub-type")
        url = link.get("href", "")
        if url.startswith("//"):
            url = "https:" + url
        elif url.startswith("/"):
            url = "https://www.qidian.com" + url
        tags = [tag.get_text(strip=True) for tag in category_nodes if tag.get_text(strip=True)]
        results.append(
            TrendItem(
                rank=len(results) + 1,
                title=title,
                author=author_node.get_text(strip=True) if author_node else "",
                category=tags[1] if len(tags) > 1 else (tags[0] if tags else ""),
                tags=tags[:5],
                intro=intro_node.get_text(" ", strip=True) if intro_node else "",
                heat="",
                url=url or base_url,
            )
        )
        if len(results) >= 30:
            break
    return results


def parse_generic_rank(html: str, base_url: str = "") -> List[TrendItem]:
    soup = BeautifulSoup(html, "lxml")
    results: List[TrendItem] = []
    seen = set()
    selectors = [
        "li a[href*='/book']",
        "li a[href*='/novel']",
        "li a[href*='/info']",
        "tr a[href*='/book']",
        "div[class*='book'] a",
        "div[class*='novel'] a",
    ]
    links = soup.select(", ".join(selectors))
    if not links:
        links = [link for link in soup.select("a") if _looks_like_book_href(link.get("href", ""))]
    for link in links:
        title = link.get_text(" ", strip=True)
        href = link.get("href", "")
        if not _looks_like_book_title(title) or title in seen or not _looks_like_book_href(href):
            continue
        seen.add(title)
        if href.startswith("//"):
            href = "https:" + href
        elif href.startswith("/") and base_url.startswith("http"):
            root = "/".join(base_url.split("/")[:3])
            href = root + href
        parent = link.find_parent(["li", "div", "tr"]) or link
        text = parent.get_text(" ", strip=True)
        results.append(
            TrendItem(
                rank=len(results) + 1,
                title=title[:80],
                author="",
                category="",
                tags=[],
                intro=text[:220],
                heat="",
                url=href or base_url,
            )
        )
        if len(results) >= 30:
            break
    return results


def _looks_like_book_title(title: str) -> bool:
    if len(title) < 3 or len(title) > 40:
        return False
    bad = {
        "首页", "登录", "注册", "更多", "排行榜", "目录", "书库", "客户端", "充值",
        "帮助中心", "作家助手", "人气榜", "月票榜", "24小时畅销榜", "分类", "搜索",
    }
    if title in bad:
        return False
    if any(fragment in title for fragment in ("帮助中心", "作家助手", "排行榜", "畅销榜", "月票榜")):
        return False
    return any("\u4e00" <= char <= "\u9fff" for char in title)


def is_valid_trend_payload(item: Dict[str, Any]) -> bool:
    return isinstance(item, dict) and _looks_like_book_title(str(item.get("title") or "").strip())


def _looks_like_book_href(href: str) -> bool:
    value = (href or "").lower()
    if not value or value.startswith(("javascript:", "mailto:", "#")):
        return False
    return any(fragment in value for fragment in ("/book", "/novel", "/info/", "/read/", "bookid", "novelid"))


def parse_csv_items(content: str, source: str = "csv") -> List[TrendItem]:
    reader = csv.DictReader(io.StringIO(content))
    items: List[TrendItem] = []
    for idx, row in enumerate(reader, start=1):
        tags = row.get("tags", "")
        items.append(
            TrendItem(
                rank=int(row.get("rank") or idx),
                title=row.get("title", "").strip(),
                author=row.get("author", "").strip(),
                category=row.get("category", "").strip(),
                tags=[tag.strip() for tag in tags.replace("，", ",").split(",") if tag.strip()],
                intro=row.get("intro", "").strip(),
                heat=row.get("heat", "").strip(),
                url=row.get("url", "").strip(),
                platform=row.get("platform", "").strip(),
                source=row.get("source", source).strip(),
                channel=row.get("channel", "").strip(),
            )
        )
    filtered = [item for item in items if item.title]
    _stamp_items(filtered, source)
    return filtered


def analyze_trend_items(items: List[TrendItem]) -> Dict[str, Any]:
    items = normalized_trend_items(list(items))
    titles = [item.title for item in items]
    intros = [item.intro for item in items]
    tags = [tag for item in items for tag in item.tags]
    categories = [item.category for item in items if item.category]
    platforms = [item.platform or _platform_from_url(item.url) for item in items if item.platform or item.url]
    channels = [item.channel for item in items if item.channel]
    keywords = top_keywords(titles + intros + tags + categories, limit=20)
    category_counts: Dict[str, int] = {}
    for category in categories:
        category_counts[category] = category_counts.get(category, 0) + 1
    tag_counts: Dict[str, int] = {}
    for tag in tags:
        tag_counts[tag] = tag_counts.get(tag, 0) + 1
    platform_counts: Dict[str, int] = {}
    for platform in platforms:
        platform_counts[platform] = platform_counts.get(platform, 0) + 1
    channel_counts: Dict[str, int] = {}
    for channel in channels:
        channel_counts[channel] = channel_counts.get(channel, 0) + 1
    title_patterns = infer_title_patterns(titles)
    reader_hooks = infer_reader_hooks(titles + intros + tags)
    heat_scores = [_heat_score(item.heat) for item in items]
    heat_scores = [score for score in heat_scores if score is not None]
    top_categories = sorted(category_counts.items(), key=lambda item: item[1], reverse=True)[:10]
    top_tags = sorted(tag_counts.items(), key=lambda item: item[1], reverse=True)[:20]
    platform_distribution = _distribution_rows(platform_counts, len(items))
    category_platform_matrix = infer_category_platform_matrix(items)
    return {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "sample_size": len(items),
        "platform_count": len(platform_counts),
        "channel_count": len(channel_counts),
        "source_quality": infer_source_quality(items),
        "platform_distribution": platform_distribution,
        "channel_distribution": _distribution_rows(channel_counts, len(items)),
        "category_platform_matrix": category_platform_matrix,
        "source_coverage": infer_source_coverage(items),
        "top_categories": top_categories,
        "category_distribution": _distribution_rows(category_counts, len(items)),
        "top_tags": top_tags,
        "tag_cloud": _distribution_rows(tag_counts, max(1, len(tags))),
        "keywords": keywords,
        "intro_keywords": top_keywords(intros, limit=16),
        "title_patterns": title_patterns,
        "title_pattern_details": infer_title_pattern_details(titles),
        "reader_hooks": reader_hooks,
        "hook_details": infer_hook_details(titles + intros + tags),
        "heat_bands": infer_heat_bands(heat_scores),
        "signal_cards": infer_signal_cards(keywords, categories, tags, title_patterns, reader_hooks),
        "opportunity_gaps": infer_opportunity_gaps(categories, tags, keywords, reader_hooks),
        "platform_angles": infer_platform_angles(platform_distribution, category_platform_matrix),
        "creation_angles": infer_creation_angles(keywords, categories, tags),
        "workflow_recommendation": [
            "榜单/CSV 只进趋势层，抽取题材、钩子、节奏和读者奖励，不把单本书设定写进正文。",
            "创作采用多轮处理：素材润色 -> 世界/文风 -> 圣经/大纲 -> 章纲 -> 正文 -> 记忆账本 -> 质检。",
            "长文拆书优先分章/分块总结，再聚合成阶段故事线和风格卡；写作时只检索相关记忆，不把全文塞给单次模型。",
            "RAG 适合保存授权文本文风、项目事实、人物状态和伏笔；市场趋势更适合做统计信号与提示词约束。",
        ],
        "market_reading": [
            "优先强化开篇目标、身份钩子和可持续升级线。",
            "每个大故事保留明确阶段奖励，小故事负责持续制造误解、竞争和反转。",
            "简介与标题中的高频元素可作为题材信号，但正文必须保持原创设定。",
        ],
    }


def _platform_from_url(url: str) -> str:
    if not url:
        return ""
    return re.sub(r"^https?://", "", url).split("/")[0].replace("www.", "")


def _distribution_rows(counts: Dict[str, int], total: int) -> List[Dict[str, Any]]:
    total = max(1, total)
    return [
        {"name": key, "count": count, "share": round(count / total, 3), "percent": round(count / total * 100, 1)}
        for key, count in sorted(counts.items(), key=lambda item: item[1], reverse=True)[:16]
    ]


def infer_category_platform_matrix(items: List[TrendItem]) -> List[Dict[str, Any]]:
    matrix: Dict[str, Dict[str, int]] = {}
    for item in items:
        platform = item.platform or _platform_from_url(item.url) or "未知平台"
        category = item.category or "未分类"
        matrix.setdefault(platform, {})[category] = matrix.setdefault(platform, {}).get(category, 0) + 1
    rows = []
    for platform, counts in matrix.items():
        top = sorted(counts.items(), key=lambda pair: pair[1], reverse=True)[:6]
        rows.append(
            {
                "platform": platform,
                "total": sum(counts.values()),
                "categories": [{"name": name, "count": count} for name, count in top],
                "lead_category": top[0][0] if top else "未分类",
            }
        )
    return sorted(rows, key=lambda row: int(row["total"]), reverse=True)


def infer_source_coverage(items: List[TrendItem]) -> Dict[str, Any]:
    total = max(1, len(items))
    platforms = {item.platform for item in items if item.platform}
    channels = {item.channel for item in items if item.channel}
    with_url = sum(1 for item in items if item.url)
    with_heat = sum(1 for item in items if item.heat)
    return {
        "platforms": len(platforms),
        "channels": len(channels),
        "with_url": with_url,
        "with_heat": with_heat,
        "url_rate": round(with_url / total, 3),
        "heat_rate": round(with_heat / total, 3),
    }


def _heat_score(value: str) -> Optional[int]:
    if not value:
        return None
    digits = re.findall(r"\d+", str(value).replace(",", ""))
    if not digits:
        return None
    return max(int(item) for item in digits)


def infer_source_quality(items: List[TrendItem]) -> Dict[str, Any]:
    total = max(1, len(items))
    with_intro = sum(1 for item in items if item.intro)
    with_category = sum(1 for item in items if item.category)
    with_tags = sum(1 for item in items if item.tags)
    with_heat = sum(1 for item in items if item.heat)
    inferred_categories = sum(1 for item in items if item.category_source == "heuristic")
    platform_categories = sum(1 for item in items if item.category_source == "platform_fallback")
    parser_categories = sum(1 for item in items if item.category_source == "parser")
    return {
        "sample_size": len(items),
        "with_intro": with_intro,
        "with_category": with_category,
        "with_tags": with_tags,
        "with_heat": with_heat,
        "category_rate": round(with_category / total, 3),
        "parser_categories": parser_categories,
        "inferred_categories": inferred_categories,
        "platform_fallback_categories": platform_categories,
        "score": round((with_intro + with_category + with_tags + with_heat) / (total * 4), 2),
    }


def infer_heat_bands(scores: List[int]) -> Dict[str, int]:
    if not scores:
        return {"high": 0, "mid": 0, "low": 0}
    ordered = sorted(scores)
    high_line = ordered[int(len(ordered) * 0.66)]
    mid_line = ordered[int(len(ordered) * 0.33)]
    return {
        "high": sum(1 for score in scores if score >= high_line),
        "mid": sum(1 for score in scores if mid_line <= score < high_line),
        "low": sum(1 for score in scores if score < mid_line),
    }


def infer_title_patterns(titles: List[str]) -> List[str]:
    patterns: List[str] = []
    joined = " ".join(titles)
    signals = [
        ("重生/回档", ["重生", "回到", "归来"]),
        ("系统/面板", ["系统", "面板", "加点"]),
        ("身份反差", ["开局", "隐藏", "假装", "扮演"]),
        ("全民/职业", ["全民", "转职", "职业", "觉醒"]),
        ("家族/婚恋冲突", ["离婚", "赘婿", "豪门", "夫人"]),
        ("修仙/异能升级", ["修仙", "异能", "灵气", "武道"]),
    ]
    for label, words in signals:
        if any(word in joined for word in words):
            patterns.append(label)
    return patterns or ["强目标标题", "身份钩子标题", "结果承诺标题"]


def infer_title_pattern_details(titles: List[str]) -> List[Dict[str, Any]]:
    joined = " ".join(titles)
    patterns = [
        ("重生/回档", ["重生", "回到", "归来"], "补偿遗憾 + 提前布局"),
        ("系统/面板", ["系统", "面板", "加点"], "可视化成长 + 阶段奖励"),
        ("身份反差", ["开局", "隐藏", "假装", "扮演"], "身份错位 + 揭露爽点"),
        ("全民/职业", ["全民", "转职", "职业", "觉醒"], "公共规则 + 排名竞争"),
        ("关系冲突", ["离婚", "退婚", "赘婿", "夫人"], "关系破局 + 身份反转"),
        ("诡异/探案", ["诡", "案", "局", "档案"], "谜题推进 + 事实反转"),
        ("修仙/异能", ["修仙", "灵气", "武道", "异能"], "规则升级 + 境界兑现"),
    ]
    rows = []
    for label, words, use in patterns:
        hits = [word for word in words if word in joined]
        if hits:
            rows.append({"pattern": label, "hits": hits, "use": use, "score": len(hits)})
    return rows or [{"pattern": "强目标标题", "hits": ["目标"], "use": "标题直接承诺问题、身份或结果", "score": 1}]


def infer_reader_hooks(texts: List[str]) -> List[str]:
    joined = " ".join(texts)
    hooks = []
    mapping = [
        ("补偿遗憾", ["重生", "回到", "弥补", "后悔"]),
        ("快速成长", ["升级", "觉醒", "系统", "修炼", "变强"]),
        ("身份揭露", ["隐藏", "身份", "秘密", "真相"]),
        ("竞争压迫", ["学院", "考核", "榜", "挑战", "对手"]),
        ("关系拉扯", ["婚", "夫人", "青梅", "女帝", "师姐"]),
        ("悬疑解谜", ["诡", "案", "局", "谜", "地宫"]),
    ]
    for label, words in mapping:
        if any(word in joined for word in words):
            hooks.append(label)
    return hooks or ["明确目标", "持续阻碍", "阶段奖励", "章末悬念"]


def infer_hook_details(texts: List[str]) -> List[Dict[str, str]]:
    joined = " ".join(texts)
    mapping = [
        ("补偿遗憾", ["重生", "回到", "后悔"], "开篇给失败记忆，前三章给一次小修正。"),
        ("快速成长", ["升级", "觉醒", "系统", "修炼"], "把成长拆成可见奖励，避免只堆数值。"),
        ("身份揭露", ["隐藏", "身份", "秘密", "真相"], "每个阶段揭开一层身份或旧事实。"),
        ("竞争压迫", ["学院", "考核", "榜", "对手"], "用公开规则制造排名、资源和淘汰压力。"),
        ("关系拉扯", ["婚", "夫人", "青梅", "师姐"], "关系变化必须推动主线选择。"),
        ("悬疑解谜", ["诡", "案", "局", "谜"], "线索、误判、反证和章尾新事实循环推进。"),
    ]
    rows = []
    for hook, words, usage in mapping:
        if any(word in joined for word in words):
            rows.append({"hook": hook, "usage": usage})
    return rows or [{"hook": "明确目标", "usage": "开篇立刻给主角目标、阻碍和第一次行动。"}]


def infer_creation_angles(keywords: List[str], categories: List[str], tags: List[str]) -> List[str]:
    pool = [item for item in keywords + categories + tags if item]
    lead = "、".join(pool[:5]) or "主角成长、强冲突、阶段爽点"
    return [
        f"围绕 {lead} 做原创组合，避免复刻单本书设定。",
        "开篇 3 章完成身份钩子、核心目标、第一阻碍和第一次小兑现。",
        "每 3-8 章一个小故事，每 15-30 章一个大故事，持续更新事实与伏笔账本。",
    ]


def infer_signal_cards(
    keywords: List[str],
    categories: List[str],
    tags: List[str],
    title_patterns: List[str],
    reader_hooks: List[str],
) -> List[Dict[str, Any]]:
    category_leads = _top_values(categories, 4)
    tag_leads = _top_values(tags, 6)
    return [
        {
            "title": "题材拥挤区",
            "signals": category_leads or ["都市", "玄幻", "悬疑"],
            "action": "只取高层读者预期，核心设定另做原创差异。",
        },
        {
            "title": "标题承诺",
            "signals": title_patterns[:5],
            "action": "标题先承诺身份、目标或结果，正文前三章兑现一次。",
        },
        {
            "title": "读者奖励",
            "signals": reader_hooks[:6],
            "action": "每个小故事安排一次可感知奖励，避免连续铺垫。",
        },
        {
            "title": "可组合元素",
            "signals": (tag_leads + keywords)[:8],
            "action": "从两个强信号加一个反差信号组合成原创卖点。",
        },
    ]


def infer_opportunity_gaps(categories: List[str], tags: List[str], keywords: List[str], hooks: List[str]) -> List[str]:
    pool = set(categories + tags + keywords + hooks)
    gaps = []
    if not any(word in pool for word in ["代价", "限制", "规则"]):
        gaps.append("补充能力/系统/金手指的限制和代价，让爽点更稳。")
    if not any(word in pool for word in ["事业", "经营", "建设", "家族"]):
        gaps.append("加入可持续经营线或势力建设线，给中段长篇续航。")
    if not any(word in pool for word in ["悬疑", "诡异", "探案", "真相"]):
        gaps.append("给主线加一个长期谜题，避免只靠升级推进。")
    if not any(word in pool for word in ["关系", "婚", "青梅", "师姐", "盟友"]):
        gaps.append("设计一条会改变主角选择的人物关系线。")
    return gaps[:5] or ["当前信号较均衡，重点做原创世界规则和阶段兑现。"]


def infer_platform_angles(platform_distribution: List[Dict[str, Any]], matrix: List[Dict[str, Any]]) -> List[str]:
    angles = []
    for row in matrix[:5]:
        platform = str(row.get("platform") or "平台")
        lead = str(row.get("lead_category") or "未分类")
        total = int(row.get("total") or 0)
        angles.append(f"{platform} 样本 {total} 条，当前领先题材是 {lead}，可用于判断该平台读者预期。")
    if len(platform_distribution) >= 3:
        angles.append("多平台分布足够时，优先找跨平台共同信号；单平台高频只作为渠道定制参考。")
    return angles or ["平台数据不足，先抓取多平台公开榜单或导入 CSV。"]


def _top_values(values: List[str], limit: int) -> List[str]:
    counts: Dict[str, int] = {}
    for value in values:
        if value:
            counts[value] = counts.get(value, 0) + 1
    return [key for key, _ in sorted(counts.items(), key=lambda item: item[1], reverse=True)[:limit]]


def seeded_trend_items() -> List[TrendItem]:
    seeds = [
        ("重生回到觉醒前", "都市", ["重生", "异能", "爽文"], "主角带着失败记忆重回关键节点，抢先布局并弥补遗憾。"),
        ("全民转职：隐藏职业", "玄幻", ["转职", "系统", "学院"], "少年觉醒罕见能力，在竞争和考核中持续升级。"),
        ("诡案局中局", "悬疑", ["诡异", "探案", "反转"], "主角被卷入连续谜案，线索背后藏着更大的组织。"),
        ("退婚后她藏不住了", "现代言情", ["退婚", "身份", "打脸"], "女主解除错误关系后，隐藏身份与事业线同步爆发。"),
        ("修仙从旧街开始", "仙侠", ["修仙", "市井", "升级"], "普通人得到古老传承，在城市夹缝中开启修行。"),
        ("开局被逐出宗门，我炼成旧神", "玄幻", ["开局", "宗门", "升级"], "少年被误判资质后进入禁地，发现旧神传承有明确代价。"),
        ("她在末日经营便利店", "科幻", ["末日", "经营", "系统"], "女主在废土节点开店，用交易网络连接幸存者势力。"),
        ("规则怪谈：档案员", "悬疑", ["规则", "怪谈", "档案"], "档案员整理异常事件时，发现每条规则都在指向自己的过去。"),
        ("离婚后我接手家族财团", "都市", ["离婚", "事业", "身份"], "主角离开错误关系后重建事业线，旧关系成为外部压力。"),
        ("灵气复苏：从小区保安开始", "都市", ["灵气复苏", "异能", "市井"], "普通岗位主角先守住身边人，再卷入城市异常治理。"),
        ("女帝师尊总想考验我", "仙侠", ["师徒", "女帝", "修炼"], "师徒关系与门派危机交织，修炼奖励背后藏着旧誓约。"),
        ("我在古代做灾年基建", "历史", ["穿越", "基建", "经营"], "主角用现代组织能力应对灾荒，逐步建立地方秩序。"),
        ("赛博修真局", "科幻", ["赛博", "修真", "组织"], "修真规则被公司化管理，主角调查一场失控飞升事故。"),
        ("高武：我的面板会说谎", "玄幻", ["高武", "面板", "反转"], "面板提示并不可靠，主角必须用经验验证成长路线。"),
        ("她把豪门当副本刷", "现代言情", ["豪门", "副本", "事业"], "女主把关系局当策略游戏，目标从脱身变成重写规则。"),
        ("诡异复苏后我成了调解员", "悬疑", ["诡异", "职业", "反差"], "主角用谈判处理异常事件，每个案件牵出一条主线真相。"),
        ("重生八零：小厂长", "现实", ["重生", "年代", "经营"], "主角回到家族小厂危机前，用经营线修复亲情和事业。"),
        ("星际废土捡到旧王冠", "科幻", ["星际", "废土", "身份"], "拾荒少年捡到旧王冠，成为多个势力追逐的误认继承人。"),
        ("全宗门都听见我的心声", "仙侠", ["读心", "宗门", "群像"], "主角心声意外泄露，改变宗门危机的同时暴露未来风险。"),
        ("开局一座妖怪客栈", "轻小说", ["经营", "妖怪", "日常"], "主角经营客栈接待异类客人，单元故事拼出世界旧约。"),
        ("长安验尸人", "历史", ["探案", "职业", "权谋"], "仵作主角在连续案件中触碰朝堂旧案，专业细节带来可信度。"),
        ("被系统绑定后我选择摆摊", "都市", ["系统", "经营", "反套路"], "系统奖励必须靠真实服务兑现，主角从摆摊进入城市商业战。"),
        ("末世列车长", "科幻", ["末世", "列车", "群像"], "一列穿过危险区的列车承载幸存者，每站解决一个资源难题。"),
        ("我靠修理法宝破案", "仙侠", ["职业", "探案", "法宝"], "修理师通过法宝损伤痕迹追查真凶，案件推动门派阴谋。"),
        ("假千金她有真剧本", "现代言情", ["假千金", "身份", "事业"], "女主知道剧情却不照走，反用信息差重建人生目标。"),
        ("从县令到天下", "历史", ["权谋", "基建", "升级"], "主角从小县治理做起，每个阶段解决一个真实治理难题。"),
        ("异能学院的旁听生", "都市", ["学院", "异能", "隐藏"], "无法登记能力的旁听生用观察破解考核，逐步进入核心班级。"),
        ("神明失业以后", "轻小说", ["神明", "都市", "日常"], "落魄神明在人间打工，日常事件背后连着信仰体系崩塌。"),
        ("黑月档案馆", "悬疑", ["档案", "组织", "诡异"], "档案馆只收失败案件，主角发现每份档案都少了一页。"),
        ("我在山海经开物流", "玄幻", ["山海", "经营", "冒险"], "主角连接异兽领地的运输线，用交易解决族群冲突。"),
        ("穿成反派后我先救城", "玄幻", ["穿书", "反派", "救赎"], "主角知道自己结局，却选择先救灾城来重建阵营。"),
        ("她的律所通往异世界", "现代言情", ["职业", "奇幻", "单元"], "律师女主处理跨世界委托，每案推进主线规则。"),
        ("灵田小地主", "仙侠", ["种田", "升级", "家族"], "主角经营灵田起家，在家族与宗门夹缝中扩张势力。"),
        ("全民御兽：我只养废兽", "玄幻", ["御兽", "学院", "逆袭"], "主角发现废兽隐藏进化链，公开规则与真实规则形成反差。"),
        ("旧城天师事务所", "都市", ["天师", "单元", "悬疑"], "小事务所处理城市异常委托，案件逐步指向旧城封印。"),
        ("她在宫斗里搞审计", "历史", ["宫斗", "职业", "反差"], "女主用账册审计切入宫廷权力，财务线带出谋局。"),
        ("末日后我给城市装心脏", "科幻", ["末日", "基建", "技术"], "工程师主角重启城市能源核心，救援线与权力线并进。"),
        ("师兄他只想退休", "仙侠", ["师兄", "反套路", "宗门"], "想退休的师兄总被迫救场，轻喜剧外壳里推进宗门危机。"),
        ("重回高三我改写竞赛线", "现实", ["重生", "校园", "成长"], "主角回到高三，用竞赛和友情弥补遗憾，避免单纯打脸。"),
        ("开局继承一座鬼城", "悬疑", ["继承", "鬼城", "经营"], "主角继承鬼城经营权，城市规则和住民秘密持续展开。"),
    ]
    platforms = [
        ("起点中文网", "男频榜"),
        ("番茄小说", "热门榜"),
        ("纵横中文网", "新书榜"),
        ("17K小说网", "潜力榜"),
        ("刺猬猫", "轻小说榜"),
        ("晋江文学城", "女频榜"),
    ]
    items = []
    for idx, (title, category, tags, intro) in enumerate(seeds, start=1):
        platform, channel = platforms[(idx - 1) % len(platforms)]
        items.append(
            TrendItem(
                rank=idx,
                title=title,
                author="seed",
                category=category,
                tags=tags,
                intro=intro,
                heat=str(10000 - idx * 200),
                url=f"seed://{platform}/{idx}",
                platform=platform,
                source="seed_market_patterns",
                channel=channel,
            )
        )
    return items


def save_snapshot(
    session: Session,
    source: str,
    items: List[TrendItem],
    note: str = "",
    fetch_status: Optional[List[Dict[str, Any]]] = None,
    data_kind: Optional[str] = None,
    parser_version: str = PARSER_VERSION,
    provenance: Optional[Dict[str, Any]] = None,
    status: str = "ok",
) -> TrendSnapshot:
    items = normalized_trend_items(list(items))
    analysis = analyze_trend_items(items)
    previous = session.exec(
        select(TrendSnapshot)
        .where(TrendSnapshot.source == source)
        .order_by(TrendSnapshot.captured_at.desc())
    ).first()
    if previous:
        analysis["delta"] = compare_trend_snapshots(
            safe_json_loads(previous.raw_json, []),
            [item.model_dump() for item in items],
        )
    if note:
        analysis["note"] = note
    if fetch_status is not None:
        analysis["fetch_status"] = fetch_status
    first = items[0] if items else None
    if data_kind is None:
        if source == "seed_market_patterns" or source.endswith("_fallback"):
            data_kind = "sample"
        elif source in {"manual", "csv"}:
            data_kind = "imported"
        else:
            data_kind = "live"
    snapshot = TrendSnapshot(
        source=source,
        platform=(first.platform if first else ""),
        channel=(first.channel if first else ""),
        data_kind=data_kind,
        status=status,
        item_count=len(items),
        parser_version=parser_version,
        provenance_json=json_dumps(provenance or {"source": source, "data_kind": data_kind}),
        raw_json=json_dumps([item.model_dump() for item in items]),
        analysis_json=json_dumps(analysis),
    )
    session.add(snapshot)
    session.commit()
    session.refresh(snapshot)
    return snapshot


def compare_trend_snapshots(previous: List[Dict[str, Any]], current: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Return explainable rank changes instead of only an opaque aggregate score."""
    previous_map = {_trend_key(item): item for item in previous if item.get("title")}
    current_map = {_trend_key(item): item for item in current if item.get("title")}
    moved = []
    for key, item in current_map.items():
        if key not in previous_map:
            continue
        old_rank = int(previous_map[key].get("rank") or 0)
        new_rank = int(item.get("rank") or 0)
        if old_rank and new_rank and old_rank != new_rank:
            moved.append({"title": item.get("title", ""), "from": old_rank, "to": new_rank, "change": old_rank - new_rank})
    moved.sort(key=lambda item: abs(item["change"]), reverse=True)
    return {
        "previous_count": len(previous_map),
        "current_count": len(current_map),
        "new_titles": [item.get("title", "") for key, item in current_map.items() if key not in previous_map][:20],
        "dropped_titles": [item.get("title", "") for key, item in previous_map.items() if key not in current_map][:20],
        "rank_changes": moved[:20],
    }


def trend_source_health(snapshots: List[TrendSnapshot]) -> Dict[str, Any]:
    settings = get_settings()
    configured = [
        source.strip()
        for source in str(settings.trend_poll_sources or "").split(",")
        if source.strip() in TREND_SOURCES
    ]
    latest_any: Dict[str, TrendSnapshot] = {}
    latest_success: Dict[str, TrendSnapshot] = {}
    for snapshot in sorted(snapshots, key=lambda item: item.captured_at, reverse=True):
        latest_any.setdefault(snapshot.source, snapshot)
        if snapshot.status == "ok" and snapshot.data_kind == "live" and snapshot.item_count:
            latest_success.setdefault(snapshot.source, snapshot)

    now = datetime.now(timezone.utc)
    freshness = max(1, int(settings.trend_freshness_minutes or 300))
    rows: List[Dict[str, Any]] = []
    for source in configured:
        meta = _source_meta(source)
        latest = latest_any.get(source)
        success = latest_success.get(source)
        age_minutes = None
        if success:
            captured = success.captured_at
            if captured.tzinfo is None:
                captured = captured.replace(tzinfo=timezone.utc)
            age_minutes = max(0, int((now - captured).total_seconds() / 60))
        latest_failed = bool(
            latest
            and latest.status != "ok"
            and (success is None or latest.captured_at >= success.captured_at)
        )
        if latest_failed:
            health = "failing"
        elif success is None:
            health = "never"
        elif age_minutes is not None and age_minutes > freshness:
            health = "stale"
        else:
            health = "healthy"
        analysis = safe_json_loads(latest.analysis_json, {}) if latest else {}
        quality = safe_json_loads(success.analysis_json, {}).get("source_quality", {}) if success else {}
        rows.append(
            {
                "source": source,
                "platform": meta["platform"],
                "channel": meta["channel"],
                "health": health,
                "last_checked_at": latest.captured_at.isoformat() if latest else None,
                "last_success_at": success.captured_at.isoformat() if success else None,
                "age_minutes": age_minutes,
                "item_count": int(success.item_count) if success else 0,
                "quality_score": quality.get("score", 0),
                "category_rate": quality.get("category_rate", 0),
                "last_error": str(analysis.get("note") or "")[:300] if latest_failed else "",
            }
        )
    order = {"failing": 0, "never": 1, "stale": 2, "healthy": 3}
    rows.sort(key=lambda item: (order.get(str(item["health"]), 4), str(item["platform"])))
    return {
        "freshness_minutes": freshness,
        "summary": {
            "configured": len(rows),
            "healthy": sum(item["health"] == "healthy" for item in rows),
            "stale": sum(item["health"] == "stale" for item in rows),
            "failing": sum(item["health"] == "failing" for item in rows),
            "never": sum(item["health"] == "never" for item in rows),
        },
        "sources": rows,
    }


def _trend_key(item: Dict[str, Any]) -> str:
    platform = re.sub(r"\s+", "", str(item.get("platform") or ""))
    title = re.sub(r"\s+", "", str(item.get("title") or "")).lower()
    return f"{platform}|{title}"
