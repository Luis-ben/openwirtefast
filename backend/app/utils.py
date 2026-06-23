import json
import re
from typing import Any, Dict, Iterable, List


def to_int(value: Any, fallback: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        match = re.search(r"-?\d+", str(value))
        if match:
            try:
                return int(match.group())
            except ValueError:
                return fallback
        return fallback


def count_cjk_words(text: str) -> int:
    chinese = re.findall(r"[\u4e00-\u9fff]", text)
    latin = re.findall(r"[A-Za-z0-9_]+", text)
    return len(chinese) + len(latin)


def clean_text(text: str) -> str:
    text = text.replace("\ufeff", "")
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{4,}", "\n\n\n", text)
    return text.strip()


def safe_json_loads(text: str, fallback: Any) -> Any:
    if not text:
        return fallback
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    match = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.S)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    start = min([i for i in [text.find("{"), text.find("[")] if i >= 0], default=-1)
    if start >= 0:
        end_char = "}" if text[start] == "{" else "]"
        end = text.rfind(end_char)
        if end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                pass
    return fallback


def json_dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def top_keywords(texts: Iterable[str], limit: int = 18) -> List[str]:
    stop = set(
        "一个 一种 他们 我们 你们 以及 但是 因为 所以 如果 这个 那个 进行 小说 主角 故事 作者 作品 时候 自己 没有 什么 可以 已经 不是".split()
    )
    joined = "\n".join(texts)
    words = re.findall(r"[\u4e00-\u9fff]{2,5}|[A-Za-z][A-Za-z0-9_-]{2,}", joined)
    scores: Dict[str, int] = {}
    for word in words:
        if word in stop:
            continue
        scores[word] = scores.get(word, 0) + 1
    return [word for word, _ in sorted(scores.items(), key=lambda item: item[1], reverse=True)[:limit]]
