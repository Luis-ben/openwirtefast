import pytest

from backend.app.graph_analysis import analyze_social_graph
from backend.app.graph_summary import summarize_factions


def _two_cluster_graph():
    """两个三角簇 + 一个桥接节点，用于稳定地触发社区检测与桥接识别。"""
    names = ["甲", "乙", "丙", "丁", "戊", "己", "桥"]
    nodes = [{"id": f"character:{name}", "label": name, "kind": "character"} for name in names]
    edges = []

    def rel(source, target):
        edges.append(
            {"source": f"character:{source}", "target": f"character:{target}", "kind": "relation", "label": "关系"}
        )

    for source, target in [("甲", "乙"), ("乙", "丙"), ("甲", "丙")]:
        rel(source, target)
    for source, target in [("丁", "戊"), ("戊", "己"), ("丁", "己")]:
        rel(source, target)
    rel("桥", "甲")
    rel("桥", "丁")
    return nodes, edges


def test_analyze_social_graph_detects_communities_and_metrics():
    nodes, edges = _two_cluster_graph()
    analysis = analyze_social_graph(nodes, edges)

    assert analysis["available"] is True
    assert analysis["metrics"]["character_count"] == 7
    assert analysis["metrics"]["community_method"] in {"leiden", "modularity"}
    assert analysis["metrics"]["community_count"] == len(analysis["communities"])
    assert any(community["size"] >= 2 for community in analysis["communities"])

    # 关键人物按中心度降序
    centralities = [person["centrality"] for person in analysis["key_characters"]]
    assert centralities == sorted(centralities, reverse=True)

    # "桥" 连接两个簇，应被识别为桥接人物
    assert any(bridge["name"] == "桥" for bridge in analysis["bridges"])

    # 每个社区的 core 必须出现在成员列表中
    for community in analysis["communities"]:
        assert community["core"] in community["members"]


def test_analyze_social_graph_degenerate_input_degrades_safely():
    nodes = [{"id": "character:独", "label": "独", "kind": "character"}]
    analysis = analyze_social_graph(nodes, [])

    assert analysis["available"] is False
    assert analysis["communities"] == []
    assert analysis["metrics"]["community_method"] == "none"


@pytest.mark.asyncio
async def test_summarize_factions_demo_mode_is_deterministic():
    nodes, edges = _two_cluster_graph()
    analysis = analyze_social_graph(nodes, edges)

    first = await summarize_factions(analysis, book_title="测试书")
    second = await summarize_factions(analysis, book_title="测试书")

    assert first["available"] is True
    assert first == second  # 演示模式无网络调用，结果确定
    assert len(first["factions"]) == len(analysis["communities"])
    for faction in first["factions"]:
        assert faction["label"]
        assert faction["summary"]
        assert faction["members"]
        if faction["core"]:
            assert faction["core"] in faction["members"]


@pytest.mark.asyncio
async def test_summarize_factions_empty_analysis():
    result = await summarize_factions({"communities": []})

    assert result["available"] is False
    assert result["factions"] == []


@pytest.mark.asyncio
async def test_summarize_factions_merges_partial_model_output():
    analysis = {
        "communities": [
            {"id": 1, "size": 2, "members": ["甲", "乙"], "core": "甲"},
            {"id": 2, "size": 2, "members": ["丙", "丁"], "core": "丙"},
        ],
        "metrics": {"community_method": "leiden"},
    }

    class _StubClient:
        available = True

        async def chat_json(self, system, user, fallback, temperature=0.3):
            # 模型仅覆盖第 1 个阵营，且 role 缺失 —— 用于验证按编号对齐 + 字段回退
            return {"factions": [{"id": 1, "label": "甲党", "summary": "由甲领导的势力。"}]}

    result = await summarize_factions(analysis, client=_StubClient())

    assert result["available"] is True
    assert result["method"] == "leiden"
    by_id = {faction["id"]: faction for faction in result["factions"]}

    # 模型提供的字段被采用
    assert by_id[1]["label"] == "甲党"
    assert by_id[1]["summary"] == "由甲领导的势力。"
    # 模型缺失的 role 回退为确定性摘要（非空）
    assert by_id[1]["role"]
    # 模型未覆盖的阵营完全回退
    assert by_id[2]["label"] == "丙一系"
    assert by_id[2]["members"] == ["丙", "丁"]
