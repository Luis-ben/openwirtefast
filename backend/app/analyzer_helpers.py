"""
拆书辅助工具 - 代码级预处理层
职责: 模型检测、启发式分析、统计、去重等纯代码逻辑
"""
import hashlib
import math
import re
from collections import Counter
from typing import Any, Dict, List, Set, Tuple

from .models import Chapter
from .llm import LLMClient
from .utils import count_cjk_words


def detect_model_context_window(llm: LLMClient) -> int:
    """
    检测模型上下文窗口大小
    根据模型名称推断能力
    """
    # 安全获取模型名称（兼容测试/fake LLM）
    try:
        settings = getattr(llm, 'settings', None)
        if settings is None:
            # 测试环境或fake LLM
            return 8000
        model_name = getattr(settings, 'chat_model', '').lower()
        if not model_name:
            return 8000
    except Exception:
        # 任何异常都返回保守默认值
        return 8000

    context_map = {
        "gpt-5": 400000,
        "gpt-4o": 128000,
        "gpt-4-turbo": 128000,
        "gpt-4": 8000,
        "gpt-3.5-turbo": 16000,
        "gpt-3.5": 16000,
        "claude-3-opus": 200000,
        "claude-3-sonnet": 200000,
        "claude-3-haiku": 200000,
        "claude-3": 200000,
        "gemini-pro": 32000,
        "gemini-1.5-pro": 1000000,
        "qwen": 32000,
        "qwen2": 32000,
        "deepseek": 32000,
        "glm-4": 128000,
        "moonshot": 128000,
        "yi-": 32000,
        "baichuan": 32000,
    }

    for key, size in context_map.items():
        if key in model_name:
            return size

    # 保守默认值
    return 8000


def extract_code_level_stats(chapters: List[Chapter]) -> Dict[str, Any]:
    """
    代码层级统计: 无需AI调用
    """
    if not chapters:
        return {
            "total_chars": 0,
            "total_words": 0,
            "chapter_count": 0,
            "avg_chapter_words": 0,
            "dialogue_density": 0.0,
            "paragraph_count": 0,
            "estimated_dialogue_ratio": 0.0,
        }

    total_chars = sum(len(ch.content or "") for ch in chapters)
    total_words = sum(count_cjk_words(ch.content or "") for ch in chapters)

    dialogue_count = 0
    paragraph_count = 0
    sentence_count = 0

    for ch in chapters:
        content = ch.content or ""
        dialogue_count += content.count("“") + content.count("”") + content.count('"') + content.count("「")
        paragraphs = [p for p in content.split("\n") if p.strip()]
        paragraph_count += len(paragraphs)

        # 句子统计
        sentence_count += len(re.findall(r'[。！？!?]', content))

    avg_sentence_length = total_words / max(1, sentence_count)
    dialogue_ratio = estimate_dialogue_ratio_advanced(chapters)

    return {
        "total_chars": total_chars,
        "total_words": total_words,
        "chapter_count": len(chapters),
        "avg_chapter_words": total_words // max(1, len(chapters)),
        "dialogue_density": round(dialogue_count / max(1, paragraph_count), 2),
        "paragraph_count": paragraph_count,
        "sentence_count": sentence_count,
        "avg_sentence_length": round(avg_sentence_length, 1),
        "estimated_dialogue_ratio": dialogue_ratio,
    }


def estimate_dialogue_ratio_advanced(chapters: List[Chapter]) -> float:
    """
    估算对话占比(基于引号和对话标记)
    """
    total_chars = 0
    dialogue_chars = 0

    for ch in chapters:
        content = ch.content or ""
        total_chars += len(content)

        # 提取对话内容
        dialogue_parts = re.findall(r'["“”]([^"“”]+)["“”]', content)
        dialogue_parts += re.findall(r'「([^」]+)」', content)
        dialogue_chars += sum(len(part) for part in dialogue_parts)

    return round(dialogue_chars / max(1, total_chars), 3)


def extract_heuristic_hints(text: str, limit: int = 30) -> Dict[str, Any]:
    """
    代码启发式提取: 为AI提供候选
    """
    # 人物候选（正则）
    character_candidates = extract_character_mentions_heuristic(text, limit=limit)

    # 关键词候选（频率统计）
    keyword_candidates = extract_keywords_frequency(text, limit=limit)

    # 事件候选（动词模式）
    event_candidates = extract_event_candidates(text, limit=min(15, limit))

    return {
        "character_hints": character_candidates,
        "keyword_hints": keyword_candidates,
        "event_hints": event_candidates,
    }


def extract_character_mentions_heuristic(text: str, limit: int = 20) -> List[str]:
    """
    启发式人物识别: 基于姓名模式
    """
    scores: Counter[str] = Counter()

    # 模式1：称谓模式
    title_pattern = r'([一-鿿]{1,4}(?:老道士|师叔|师兄|师弟|师姐|师妹|师父|师尊|长老|世子|散人|真人|老祖|道人|公子|小姐|夫人|王爷|将军|道长))'
    for match in re.finditer(title_pattern, text):
        name = match.group(1)
        scores[name] += 3

    # 模式2：动作模式
    action_words = ["说道", "问道", "笑道", "喝道", "叹道", "沉声", "低声", "冷笑", "点头", "摇头"]
    action_pattern = r'([一-鿿]{2,4})(?:' + '|'.join(action_words) + r')'
    for match in re.finditer(action_pattern, text):
        name = match.group(1)
        if not _is_stopword(name):
            scores[name] += 1

    # 模式3：姓名模式（姓+名）
    single_surnames = "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦许何吕张孔曹严华金魏陶姜谢邹喻柏水窦章云苏潘葛范彭郎鲁韦昌马苗方俞任袁柳鲍史唐费廉岑薛雷贺倪汤罗毕郝邬安常乐时傅皮卞齐康伍余元卜顾孟平黄穆萧尹姚邵湛汪祁毛禹狄米贝明伏成戴谈宋庞熊纪舒屈项祝董梁杜阮蓝闵席季强贾路江童颜郭梅盛林刁钟徐邱骆高夏蔡田胡凌霍虞柯管卢莫房解应宗丁宣邓郁单杭洪左石崔吉龚程陆荣翁荀惠甄宁甘武符刘景詹龙叶"
    compound_surnames = "司马|诸葛|欧阳|上官|慕容|东方|宇文|长孙|令狐|轩辕"
    surname_pattern = rf'((?:{compound_surnames}|[{single_surnames}])[一-鿿]{{1,2}})(?=[，。、“”"！？!?\s]|在|又|和|与|对|向|说|想|问|道)'
    for match in re.finditer(surname_pattern, text):
        name = match.group(1)
        if len(name) >= 2 and not _is_stopword(name):
            scores[name] += 2

    # 排序返回
    return [name for name, _ in scores.most_common(limit)]


def extract_keywords_frequency(text: str, limit: int = 30) -> List[str]:
    """
    基于频率的关键词提取
    """
    # 分词（简单基于标点）
    words = []
    for segment in re.split(r"[，。、！？；：“”\"'（）\s]+", text):
        segment = segment.strip()
        if len(segment) >= 2 and len(segment) <= 6:
            words.append(segment)

    # 过滤停用词
    stopwords = {"这个", "那个", "一个", "什么", "怎么", "如何", "为什么", "因为", "所以",
                 "但是", "然而", "不过", "虽然", "虽说", "可是", "只是", "就是", "正是"}

    counter = Counter(word for word in words if word not in stopwords and not _is_stopword(word))

    return [word for word, _ in counter.most_common(limit)]


def extract_event_candidates(text: str, limit: int = 15) -> List[str]:
    """
    提取候选事件(基于动词模式)
    """
    # 关键动作词
    action_verbs = ["发现", "决定", "出手", "追", "杀", "救", "逃", "修炼", "暴露", "交易",
                    "冲突", "计划", "获得", "失去", "离开", "到达", "遇见", "战斗", "死亡",
                    "觉醒", "突破", "领悟", "继承", "挑战", "结盟", "背叛"]

    sentences = re.split(r'[。！？]', text)
    events = []

    for sentence in sentences:
        sentence = sentence.strip()
        if len(sentence) < 10 or len(sentence) > 200:
            continue

        # 包含动作词的句子
        if any(verb in sentence for verb in action_verbs):
            # 简化句子
            simplified = re.sub(r'\s+', '', sentence)[:120]
            events.append(simplified)

            if len(events) >= limit:
                break

    return events


def deduplicate_extractions(chunk_results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    代码级去重: 合并重复人物/事实/关系
    """
    seen_characters: Dict[str, Dict[str, Any]] = {}
    seen_facts: Dict[str, Dict[str, Any]] = {}
    seen_relations: Set[Tuple[str, str, str]] = set()

    for result in chunk_results:
        # 人物去重
        for char in result.get("characters", []):
            if not isinstance(char, dict):
                continue
            name = char.get("name", "")
            if not name:
                continue

            if name not in seen_characters:
                seen_characters[name] = char.copy()
            else:
                # 合并：保留更长的描述
                existing = seen_characters[name]
                for key in ["role", "motivation", "state", "notes"]:
                    char_val = str(char.get(key, ""))
                    existing_val = str(existing.get(key, ""))
                    if len(char_val) > len(existing_val):
                        existing[key] = char_val

        # 事实去重
        for fact in result.get("facts", []):
            if not isinstance(fact, dict):
                continue
            content = fact.get("content", "")
            if not content:
                continue
            normalized = re.sub(r"\s+", "", content)[:200]
            if normalized not in seen_facts:
                seen_facts[normalized] = fact

        # 关系去重
        for rel in result.get("relations", []):
            if not isinstance(rel, dict):
                continue
            source = rel.get("source", "")
            target = rel.get("target", "")
            rel_type = rel.get("type", "")
            if source and target and rel_type:
                key = (source, target, rel_type)
                seen_relations.add(key)

    return {
        "unique_characters": list(seen_characters.values()),
        "unique_facts": list(seen_facts.values()),
        "unique_relations": [{"source": s, "target": t, "type": r} for s, t, r in seen_relations],
        "unique_character_count": len(seen_characters),
        "unique_fact_count": len(seen_facts),
        "unique_relation_count": len(seen_relations),
    }


def compute_text_hash(text: str) -> str:
    """
    计算文本哈希(用于缓存)
    """
    return hashlib.md5(text.encode('utf-8', errors='ignore')).hexdigest()


def _is_stopword(word: str) -> bool:
    """
    判断是否为停用词
    """
    stopwords = {
        "一个", "这个", "那个", "自己", "他们", "我们", "众人", "小辈", "后辈",
        "时候", "时间", "方向", "方法", "颜色", "心中", "脸上", "眼中", "手中",
        "不过", "但是", "然而", "因为", "所以", "如果", "虽然", "可是", "只是",
        "就是", "正是", "便是", "原来", "难道", "竟然", "果然", "居然", "忽然",
    }

    if word in stopwords:
        return True

    # 包含虚词
    if any(char in word for char in "的得着过在了不没很又还与和及或而其此他她你我咱俺们是就都个从也只"):
        return True

    return False


def chunk_text_smart(
    text: str,
    max_chars: int = 3200,
    overlap: int = 200,
    prefer_sentence_boundary: bool = True
) -> List[str]:
    """
    智能分块: 优先在句子边界切分
    """
    if len(text) <= max_chars:
        return [text]

    chunks: List[str] = []
    start = 0

    while start < len(text):
        end = min(len(text), start + max_chars)
        chunk = text[start:end]

        # 如果不是最后一块，尝试在句子边界切分
        if end < len(text) and prefer_sentence_boundary:
            # 查找句子结束标记
            for delimiter in ["。", "！", "？", "!", "?", "\n\n"]:
                split_pos = chunk.rfind(delimiter)
                if split_pos > max_chars * 0.6:  # 至少保留60%
                    end = start + split_pos + len(delimiter)
                    chunk = text[start:end]
                    break

        chunks.append(chunk.strip())

        if end >= len(text):
            break

        # 下一块起点（有重叠）
        start = max(start + 1, end - overlap)

    return chunks


def merge_style_samples(style_samples: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    合并多个文风样本
    """
    if not style_samples:
        return {}

    # 收集所有值
    tones = []
    pacings = []
    hooks = []
    conflicts = []

    for sample in style_samples:
        if not isinstance(sample, dict):
            continue
        if sample.get("tone"):
            tones.append(sample["tone"])
        if sample.get("pacing"):
            pacings.append(sample["pacing"])
        if sample.get("hooks"):
            hooks.extend(sample["hooks"] if isinstance(sample["hooks"], list) else [sample["hooks"]])
        if sample.get("conflicts"):
            conflicts.extend(sample["conflicts"] if isinstance(sample["conflicts"], list) else [sample["conflicts"]])

    # 取最常见的
    return {
        "tone": _most_common_str(tones),
        "pacing": _most_common_str(pacings),
        "hooks": list(set(hooks))[:10],
        "conflicts": list(set(conflicts))[:10],
    }


def _most_common_str(items: List[str]) -> str:
    """
    返回最常见的字符串
    """
    if not items:
        return ""
    counter = Counter(items)
    return counter.most_common(1)[0][0] if counter else ""
