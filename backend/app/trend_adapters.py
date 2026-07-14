from dataclasses import dataclass
from typing import Dict, List, Sequence
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from .schemas import TrendItem


@dataclass(frozen=True)
class RankAdapter:
    item_selectors: Sequence[str]
    title_selectors: Sequence[str]
    author_selectors: Sequence[str] = ()
    category_selectors: Sequence[str] = ()
    intro_selectors: Sequence[str] = ()
    heat_selectors: Sequence[str] = ()
    href_signals: Sequence[str] = ("/book", "/novel", "/info/", "/read/")


ADAPTERS: Dict[str, RankAdapter] = {
    "zongheng": RankAdapter(
        item_selectors=(".rank_d_list", ".rank-list li", ".book-item", "li.rank-item"),
        title_selectors=(".rank_d_b_name a", ".book-name a", "h2 a", "h3 a"),
        author_selectors=(".rank_d_b_cate a", ".author", "a[href*='author']"),
        category_selectors=(".rank_d_b_cate a", ".category", ".tag"),
        intro_selectors=(".rank_d_b_info", ".intro", ".desc"),
        heat_selectors=(".rank_d_b_ticket", ".number", ".heat"),
    ),
    "17k": RankAdapter(
        item_selectors=(".alltable tr", ".rank_cont li", ".booklist li", "li[class*='rank']"),
        title_selectors=(".td3 a", ".bookname a", "h3 a", "a[href*='/book/']"),
        author_selectors=(".author", ".td4 a", "a[href*='author']"),
        category_selectors=(".category", ".td2", ".tag"),
        intro_selectors=(".intro", ".bookintro", ".desc"),
        heat_selectors=(".td6", ".number", ".hot"),
    ),
    "fanqie": RankAdapter(
        item_selectors=("[class*='rank-book']", "[class*='book-item']", "li[class*='rank']"),
        title_selectors=("[class*='book-name']", "[class*='title'] a", "a[href*='/page/']", "h3 a"),
        author_selectors=("[class*='author']",),
        category_selectors=("[class*='category']", "[class*='tag']"),
        intro_selectors=("[class*='abstract']", "[class*='intro']", "[class*='desc']"),
        heat_selectors=("[class*='read-count']", "[class*='heat']"),
        href_signals=("/page/", "/reader/", "/novel/"),
    ),
    "jinjiang": RankAdapter(
        item_selectors=("table tr", ".ranktable tr", "li[class*='rank']"),
        title_selectors=("a[href*='onebook.php']", "a[href*='novelid']"),
        author_selectors=("a[href*='authorid']", ".author"),
        category_selectors=(".category", "td:nth-of-type(2)"),
        heat_selectors=(".click", "td:last-of-type"),
        href_signals=("onebook.php", "novelid"),
    ),
    "qimao": RankAdapter(
        item_selectors=("[class*='rank'] li", "[class*='book-item']", ".qm-rank-item"),
        title_selectors=("[class*='book-name'] a", "[class*='title'] a", "a[href*='/shuku/']"),
        author_selectors=("[class*='author']",),
        category_selectors=("[class*='category']", "[class*='tag']"),
        intro_selectors=("[class*='intro']", "[class*='desc']"),
        heat_selectors=("[class*='heat']", "[class*='count']"),
        href_signals=("/shuku/", "/book/", "/novel/"),
    ),
    "feilu": RankAdapter(
        item_selectors=(".TwoBox02_01", ".book_list li", "li[class*='rank']", "tr"),
        title_selectors=(".fontSize16andHei a", ".bookname a", "a[href*='/Novel/']"),
        author_selectors=(".author", "a[href*='author']"),
        category_selectors=(".sort", ".category"),
        intro_selectors=(".intro", ".describe"),
        heat_selectors=(".click", ".hot"),
        href_signals=("/novel/", "/book/"),
    ),
    "ciweimao": RankAdapter(
        item_selectors=(".rank-list li", ".book-list li", "li[class*='rank']"),
        title_selectors=(".book-name a", ".title a", "a[href*='book']"),
        author_selectors=(".author", "a[href*='author']"),
        category_selectors=(".category", ".tag"),
        intro_selectors=(".intro", ".desc"),
        heat_selectors=(".num", ".hot"),
    ),
}


DEFAULT_ADAPTER = RankAdapter(
    item_selectors=("li[class*='rank']", "div[class*='book-item']", "div[class*='novel-item']", "table tr"),
    title_selectors=("h2 a", "h3 a", ".book-name a", ".title a", "a[href*='/book']", "a[href*='/novel']"),
    author_selectors=(".author", "a[href*='author']"),
    category_selectors=(".category", ".tag"),
    intro_selectors=(".intro", ".desc", ".abstract"),
    heat_selectors=(".heat", ".hot", ".number"),
)


def parse_with_adapter(source: str, html: str, base_url: str = "") -> List[TrendItem]:
    key = _adapter_key(source)
    adapter = ADAPTERS.get(key, DEFAULT_ADAPTER)
    soup = BeautifulSoup(html, "lxml")
    nodes: List[Tag] = []
    for selector in adapter.item_selectors:
        nodes.extend(node for node in soup.select(selector) if isinstance(node, Tag))
    results: List[TrendItem] = []
    seen = set()
    for node in nodes:
        link = _select_first(node, adapter.title_selectors)
        if not link:
            continue
        title = link.get_text(" ", strip=True)
        href = str(link.get("href") or "")
        if not _valid_title(title) or not _valid_href(href, adapter.href_signals):
            continue
        normalized = "".join(title.split()).lower()
        if normalized in seen:
            continue
        seen.add(normalized)
        author = _text(node, adapter.author_selectors)
        category = _text(node, adapter.category_selectors)
        intro = _text(node, adapter.intro_selectors)
        heat = _text(node, adapter.heat_selectors)
        results.append(
            TrendItem(
                rank=len(results) + 1,
                title=title[:80],
                author=author[:80],
                category=category[:40],
                tags=[category[:40]] if category else [],
                intro=intro[:300],
                heat=heat[:80],
                url=urljoin(base_url, href) if base_url else href,
            )
        )
        if len(results) >= 50:
            break
    return results


def _adapter_key(source: str) -> str:
    value = (source or "").lower()
    for key in ADAPTERS:
        if value == key or value.startswith(f"{key}_"):
            return key
    return "default"


def _select_first(node: Tag, selectors: Sequence[str]) -> Tag | None:
    for selector in selectors:
        selected = node.select_one(selector)
        if isinstance(selected, Tag):
            return selected
    return None


def _text(node: Tag, selectors: Sequence[str]) -> str:
    selected = _select_first(node, selectors)
    return selected.get_text(" ", strip=True) if selected else ""


def _valid_title(title: str) -> bool:
    compact = "".join((title or "").split())
    if len(compact) < 2 or len(compact) > 40:
        return False
    blocked = ("首页", "登录", "注册", "更多", "帮助中心", "作家助手", "排行榜", "月票榜", "畅销榜", "客户端")
    return not any(word in compact for word in blocked) and any("\u4e00" <= char <= "\u9fff" for char in compact)


def _valid_href(href: str, signals: Sequence[str]) -> bool:
    value = (href or "").lower()
    if not value or value.startswith(("#", "javascript:", "mailto:")):
        return False
    return any(signal.lower() in value for signal in signals)
