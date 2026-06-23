import re
from pathlib import Path
from typing import List, Tuple

from ebooklib import epub

from .utils import clean_text, count_cjk_words


CHAPTER_RE = re.compile(
    r"^\s*(第[零〇一二两三四五六七八九十百千万\d]+[章节卷集部回].{0,40}|[卷序][一二三四五六七八九十\d]+.{0,40}|Chapter\s+\d+.{0,40})\s*$",
    re.I | re.M,
)


def read_book_file(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".txt", ".md"}:
        raw = path.read_bytes()
        if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
            return clean_text(raw.decode("utf-16"))
        for encoding in ("utf-8-sig", "utf-8", "utf-16", "gb18030", "big5"):
            try:
                return clean_text(raw.decode(encoding))
            except UnicodeDecodeError:
                continue
        return clean_text(raw.decode("utf-8", errors="ignore"))
    if suffix == ".epub":
        book = epub.read_epub(str(path))
        parts: List[str] = []
        for item in book.get_items():
            if item.get_type() == 9:
                text = re.sub(r"<[^>]+>", "\n", item.get_content().decode("utf-8", errors="ignore"))
                parts.append(text)
        return clean_text("\n".join(parts))
    raise ValueError("Only txt, md and epub files are supported.")


def split_chapters(text: str, fallback_chars: int = 9000) -> List[Tuple[str, str]]:
    matches = list(CHAPTER_RE.finditer(text))
    chapters: List[Tuple[str, str]] = []

    if len(matches) >= 2:
        for idx, match in enumerate(matches):
            start = match.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
            title = match.group(1).strip()
            content = clean_text(text[start:end])
            if content:
                chapters.append((title, content))
        return chapters

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
    current: List[str] = []
    current_len = 0
    chapter_no = 1
    for para in paragraphs:
        current.append(para)
        current_len += len(para)
        if current_len >= fallback_chars:
            chapters.append((f"自动分章 {chapter_no}", clean_text("\n\n".join(current))))
            chapter_no += 1
            current = []
            current_len = 0
    if current:
        chapters.append((f"自动分章 {chapter_no}", clean_text("\n\n".join(current))))
    if not chapters and text:
        chapters.append(("全文", text))
    return chapters


def chunk_text(text: str, max_chars: int = 2600, overlap: int = 180) -> List[str]:
    if len(text) <= max_chars:
        return [text]
    chunks: List[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + max_chars)
        chunk = text[start:end]
        split_at = max(chunk.rfind("\n"), chunk.rfind("。"), chunk.rfind("！"), chunk.rfind("？"))
        if split_at > max_chars * 0.55:
            end = start + split_at + 1
            chunk = text[start:end]
        chunks.append(clean_text(chunk))
        if end >= len(text):
            break
        start = max(0, end - overlap)
    return chunks


def chapter_stats(content: str) -> dict:
    dialogue_marks = content.count("“") + content.count('"')
    paragraphs = max(1, len([p for p in content.splitlines() if p.strip()]))
    return {
        "word_count": count_cjk_words(content),
        "dialogue_density": round(dialogue_marks / paragraphs, 2),
        "paragraphs": paragraphs,
    }
