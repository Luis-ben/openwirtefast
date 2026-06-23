from backend.app.book_parser import chunk_text, split_chapters
from backend.app.utils import count_cjk_words, safe_json_loads


def test_split_chinese_chapters():
    text = "第一章 风起\n主角醒来。\n\n第二章 入局\n新的敌人出现。"
    chapters = split_chapters(text)
    assert len(chapters) == 2
    assert chapters[0][0].startswith("第一章")
    assert "新的敌人" in chapters[1][1]


def test_split_fallback():
    text = "\n\n".join([f"段落{i}，这里有很多内容。" for i in range(80)])
    chapters = split_chapters(text, fallback_chars=200)
    assert len(chapters) > 1


def test_chunk_text_overlap():
    chunks = chunk_text("甲" * 7000, max_chars=1000, overlap=100)
    assert len(chunks) >= 7
    assert all(chunk for chunk in chunks)


def test_safe_json_loads_fenced():
    data = safe_json_loads("```json\n{\"a\": 1}\n```", {})
    assert data["a"] == 1


def test_count_cjk_words():
    assert count_cjk_words("主角abc123") == 3


def test_split_million_character_synthetic_text():
    paragraph = (
        "林澈沿着旧街向前，雨水落在铜钱边缘，星图亮起一枚微弱的光点。"
        "他必须在巡夜司封街之前找到线索，否则许晚留下的提醒就会变成最后的警告。"
    )
    chapters = []
    for index in range(1, 181):
        body = "\n".join([paragraph] * 96)
        chapters.append(f"第{index}章 压力升级\n{body}")
    text = "\n\n".join(chapters)
    assert len(text) > 1_000_000

    parsed = split_chapters(text)

    assert len(parsed) == 180
    assert parsed[0][0].startswith("第1章")
    assert "巡夜司" in parsed[-1][1]
