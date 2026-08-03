import re
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List


@dataclass
class ContextSection:
    name: str
    content: str
    priority: int = 50
    max_chars: int = 6000
    required: bool = False


class ContextBudgetExceeded(ValueError):
    """Raised when lossless context exceeds the configured input budget."""


def compile_context(
    sections: Iterable[ContextSection],
    token_budget: int = 18000,
    auto_compress: bool = True,
) -> Dict[str, Any]:
    """Compile prompt context by priority and expose every truncation decision."""
    budget_chars = max(1200, int(token_budget * 1.2))
    ordered = sorted(sections, key=lambda item: (item.required, item.priority), reverse=True)

    if not auto_compress:
        normalized = [(section, _normalize(section.content)) for section in ordered]
        normalized = [(section, content) for section, content in normalized if content]
        required_chars = sum(len(section.name) + len(content) + 5 for section, content in normalized)
        if required_chars > budget_chars:
            raise ContextBudgetExceeded(
                f"Context needs about {required_chars} characters but the configured budget is {budget_chars}."
            )
        output = [f"【{section.name}】\n{content}" for section, content in normalized]
        manifest = [
            {
                "name": section.name,
                "included": True,
                "original_chars": len(content),
                "included_chars": len(content),
                "truncated": False,
                "priority": section.priority,
            }
            for section, content in normalized
        ]
        compiled = "\n\n".join(output)
        return {
            "text": compiled,
            "manifest": manifest,
            "characters": len(compiled),
            "estimated_tokens": estimate_tokens(compiled),
            "token_budget": token_budget,
            "truncated": False,
        }

    output: List[str] = []
    manifest: List[Dict[str, Any]] = []
    used = 0

    for section in ordered:
        content = _normalize(section.content)
        if not content:
            continue
        allowed = min(section.max_chars, max(0, budget_chars - used))
        if allowed < 240 and not section.required:
            manifest.append({"name": section.name, "included": False, "reason": "budget_exhausted"})
            continue
        excerpt = _balanced_excerpt(content, max(240, allowed))
        block = f"【{section.name}】\n{excerpt}"
        output.append(block)
        used += len(block)
        manifest.append(
            {
                "name": section.name,
                "included": True,
                "original_chars": len(content),
                "included_chars": len(excerpt),
                "truncated": len(excerpt) < len(content),
                "priority": section.priority,
            }
        )
        if used >= budget_chars:
            break

    compiled = "\n\n".join(output)
    return {
        "text": compiled,
        "manifest": manifest,
        "characters": len(compiled),
        "estimated_tokens": estimate_tokens(compiled),
        "token_budget": token_budget,
        "truncated": any(item.get("truncated") or not item.get("included") for item in manifest),
    }


def format_evidence_hits(hits: Iterable[Dict[str, Any]], prefix: str = "R") -> str:
    rows = []
    for index, hit in enumerate(hits, start=1):
        citation = hit.get("citation") if isinstance(hit.get("citation"), dict) else {}
        chapter = citation.get("chapter_id") or hit.get("chapter_no") or "-"
        chunk = citation.get("chunk_id") or hit.get("source_id") or "-"
        label = f"[{prefix}{index} ch={chapter} chunk={chunk}]"
        rows.append(f"{label} {str(hit.get('content') or '')[:1800]}")
    return "\n".join(rows)


def estimate_tokens(value: str) -> int:
    chinese = len(re.findall(r"[\u4e00-\u9fff]", value or ""))
    latin = len(re.findall(r"[A-Za-z0-9_]+", value or ""))
    punctuation = len(re.findall(r"[^\w\s\u4e00-\u9fff]", value or ""))
    return max(1, int(chinese * 0.8 + latin * 1.25 + punctuation * 0.25))


def _balanced_excerpt(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    if limit < 120:
        return value[:limit]
    head = int(limit * 0.68)
    tail = limit - head - 18
    return value[:head].rstrip() + "\n...[已压缩]...\n" + value[-tail:].lstrip()


def _normalize(value: Any) -> str:
    return re.sub(r"\n{4,}", "\n\n\n", str(value or "")).strip()
