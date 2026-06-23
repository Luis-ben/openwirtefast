"""人物关系图谱分析（基于 networkx 的轻量 GraphRAG 能力）。

在 graph.py 已构建的 nodes/edges 之上做真正的图分析：
- PageRank 中心度：识别核心人物（谁是真正的主角/枢纽）
- 介数中心度：识别"桥接人物"（连接不同势力的关键角色）
- 社区检测：识别人物势力/阵营聚类。优先使用 Leiden 算法
  （python-igraph + leidenalg，社区质量更高），未安装时回退到 networkx
  自带的贪心模块度算法，再退化为空。

networkx 为可选依赖；igraph/leidenalg 为可选增强依赖。任一缺失或图过小时
均安全退化，绝不影响主流程。
"""
from typing import Any, Dict, List, Optional, Tuple


def analyze_social_graph(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]]) -> Dict[str, Any]:
    empty = {
        "available": False,
        "key_characters": [],
        "bridges": [],
        "communities": [],
        "metrics": {"character_count": 0, "relation_count": 0, "community_count": 0, "community_method": "none"},
    }

    try:
        import networkx as nx  # type: ignore
    except Exception:
        return empty

    # 只取人物节点与人物间的关系边构成社交图
    character_ids = {node["id"] for node in nodes if node.get("kind") == "character"}
    label_by_id = {node["id"]: node.get("label", node["id"]) for node in nodes}
    relation_edges = [
        edge
        for edge in edges
        if edge.get("kind") == "relation"
        and edge.get("source") in character_ids
        and edge.get("target") in character_ids
    ]

    if len(character_ids) < 2 or not relation_edges:
        return empty

    graph = nx.Graph()
    # 只把"真正有关系"的人物纳入社交图：孤立人物（含抽取噪声）会稀释中心度与社区，
    # 因此不再 add_nodes_from(全部人物)，让 add_edge 自然只创建有连接的节点。
    for edge in relation_edges:
        source, target = edge["source"], edge["target"]
        if source == target:
            continue
        if graph.has_edge(source, target):
            graph[source][target]["weight"] += 1
        else:
            graph.add_edge(source, target, weight=1)

    if graph.number_of_edges() == 0:
        return empty

    def to_name(node_id: str) -> str:
        return label_by_id.get(node_id, node_id)

    # PageRank 中心度（核心人物）
    pagerank = _pagerank(graph)

    key_characters = [
        {
            "name": to_name(node_id),
            "centrality": round(score, 4),
            "degree": graph.degree(node_id),
        }
        for node_id, score in sorted(pagerank.items(), key=lambda item: item[1], reverse=True)
    ][:15]

    # 介数中心度（桥接人物：连接不同群体的枢纽）
    bridges: List[Dict[str, Any]] = []
    try:
        betweenness = nx.betweenness_centrality(graph, weight="weight")
        bridges = [
            {"name": to_name(node_id), "bridge_score": round(score, 4)}
            for node_id, score in sorted(betweenness.items(), key=lambda item: item[1], reverse=True)
            if score > 0
        ][:8]
    except Exception:
        bridges = []

    # 社区检测（人物势力/阵营）：优先 Leiden，回退贪心模块度
    communities, community_method = _detect_communities(graph, label_by_id, pagerank)

    return {
        "available": True,
        "key_characters": key_characters,
        "bridges": bridges,
        "communities": communities,
        "metrics": {
            "character_count": graph.number_of_nodes(),
            "relation_count": graph.number_of_edges(),
            "community_count": len(communities),
            "community_method": community_method,
        },
    }


def _pagerank(graph: Any, alpha: float = 0.85, max_iter: int = 100, tol: float = 1.0e-9) -> Dict[str, float]:
    """加权 PageRank。优先用 networkx，缺失 scipy 时回退到纯 Python 幂迭代。

    networkx 3.x 的 ``pagerank`` 依赖 scipy；缺失时会抛 ModuleNotFoundError。此前的
    回退是"均匀分布"，会让所有人物中心度相等、核心人物排序完全失真（实测中主角被
    噪声节点淹没）。改为纯 Python 幂迭代后，无论是否安装 scipy，核心人物排序都正确。
    """
    import networkx as nx  # type: ignore

    try:
        return nx.pagerank(graph, alpha=alpha, weight="weight")
    except Exception:
        pass

    nodes = list(graph.nodes())
    count = len(nodes)
    if count == 0:
        return {}
    rank = {node: 1.0 / count for node in nodes}
    weighted_degree = {
        node: sum(graph[node][neighbor].get("weight", 1) for neighbor in graph[node])
        for node in nodes
    }
    for _ in range(max_iter):
        updated = dict.fromkeys(nodes, 0.0)
        dangling = sum(rank[node] for node in nodes if weighted_degree[node] == 0)
        for node in nodes:
            degree = weighted_degree[node]
            if degree == 0:
                continue
            share = alpha * rank[node] / degree
            for neighbor in graph[node]:
                updated[neighbor] += share * graph[node][neighbor].get("weight", 1)
        base = (1.0 - alpha) / count + alpha * dangling / count
        for node in nodes:
            updated[node] += base
        delta = sum(abs(updated[node] - rank[node]) for node in nodes)
        rank = updated
        if delta < tol:
            break
    return rank


def _detect_communities(
    graph: Any,
    label_by_id: Dict[str, str],
    pagerank: Dict[str, float],
) -> Tuple[List[Dict[str, Any]], str]:
    """运行社区检测，返回 (社区列表, 使用的方法名)。

    依次尝试：Leiden（igraph+leidenalg）→ networkx 贪心模块度 → 空。
    """
    groups = _leiden_groups(graph)
    method = "leiden"
    if groups is None:
        groups = _greedy_groups(graph)
        method = "modularity"
    if groups is None:
        return [], "none"
    return _build_communities(groups, label_by_id, pagerank, graph), method


def _leiden_groups(graph: Any) -> Optional[List[List[str]]]:
    """用 Leiden 算法划分社区，按权重优化模块度；不可用时返回 None。"""
    try:
        import igraph as ig  # type: ignore
        import leidenalg  # type: ignore
    except Exception:
        return None
    try:
        node_ids = list(graph.nodes())
        index_of = {node_id: index for index, node_id in enumerate(node_ids)}
        ig_graph = ig.Graph(n=len(node_ids), directed=False)
        edge_indices: List[Tuple[int, int]] = []
        weights: List[float] = []
        for source, target, data in graph.edges(data=True):
            edge_indices.append((index_of[source], index_of[target]))
            weights.append(float(data.get("weight", 1)))
        ig_graph.add_edges(edge_indices)
        partition = leidenalg.find_partition(
            ig_graph,
            leidenalg.ModularityVertexPartition,
            weights=weights or None,
            seed=42,
        )
        groups: Dict[int, List[str]] = {}
        for vertex_index, community_id in enumerate(partition.membership):
            groups.setdefault(community_id, []).append(node_ids[vertex_index])
        return list(groups.values())
    except Exception:
        return None


def _greedy_groups(graph: Any) -> Optional[List[List[str]]]:
    """networkx 自带的贪心模块度社区划分；不可用时返回 None。"""
    try:
        from networkx.algorithms.community import greedy_modularity_communities  # type: ignore

        return [list(community) for community in greedy_modularity_communities(graph, weight="weight")]
    except Exception:
        return None


def _build_communities(
    groups: List[List[str]],
    label_by_id: Dict[str, str],
    pagerank: Dict[str, float],
    graph: Any,
) -> List[Dict[str, Any]]:
    """把节点 id 分组转换为对外的社区结构，成员按 PageRank 降序、核心人物居首。

    PageRank 在高度对称的小图上可能完全并列，因此用 (PageRank, 度数, 名称) 复合
    排序，确保核心人物选取既贴近"枢纽"直觉又完全确定（不受集合迭代顺序影响）。
    """
    def member_rank(node_id: str) -> Tuple[float, int, str]:
        return (pagerank.get(node_id, 0.0), graph.degree(node_id), label_by_id.get(node_id, node_id))

    communities: List[Dict[str, Any]] = []
    ordered_groups = sorted(
        groups,
        key=lambda group: (
            max((pagerank.get(node_id, 0.0) for node_id in group), default=0.0),
            len(group),
        ),
        reverse=True,
    )
    for group in ordered_groups:
        sorted_ids = sorted(group, key=member_rank, reverse=True)
        members = [label_by_id.get(node_id, node_id) for node_id in sorted_ids]
        if len(members) < 2:
            continue
        communities.append(
            {
                "id": len(communities) + 1,
                "size": len(members),
                "members": members[:20],
                "core": members[0] if members else "",
            }
        )
    return communities
