"""人物势力（社区）摘要：在 graph_analysis 的社区检测之上，用 LLM 生成阵营简介。

可选能力：
- 配置了 OPENAI_API_KEY 时，调用一次 LLM 为各社区生成「阵营名 / 一句话定位 / 简介」。
- 未配置（演示 / 离线 / 测试）时，回退到基于成员名的确定性摘要，保证可用且无网络调用。

该流程不在常规图谱构建路径中（异步、按需触发），避免拖慢图谱视图。
"""
from typing import Any, Dict, List, Optional

from .llm import LLMClient


_SYSTEM = (
    "你是中文小说的人物关系分析助手。给定若干由社区检测得到的人物群体，"
    "请为每个群体起一个贴切的阵营名称、一句话定位，以及两三句简介，"
    "说明该群体在故事中的角色与彼此关系。只依据给定信息，不要杜撰具体情节。"
)


async def summarize_factions(
    analysis: Dict[str, Any],
    *,
    book_title: Optional[str] = None,
    client: Optional[LLMClient] = None,
    max_factions: int = 8,
) -> Dict[str, Any]:
    """为社区检测结果生成阵营摘要。

    返回 ``{"available": bool, "method": str, "factions": [...]}``；每个 faction 含
    ``id / core / size / members`` 以及 ``label / role / summary``。无社区时 ``available`` 为 False。
    """
    communities = list((analysis or {}).get("communities") or [])[:max_factions]
    method = _method(analysis)
    if not communities:
        return {"available": False, "method": method, "factions": []}

    fallback = {"factions": [_fallback_faction(community) for community in communities]}

    client = client or LLMClient()
    data = await client.chat_json(
        system=_SYSTEM,
        user=_user_prompt(communities, book_title),
        fallback=fallback,
        temperature=0.4,
    )

    return {"available": True, "method": method, "factions": _merge(communities, data, fallback)}


def _method(analysis: Optional[Dict[str, Any]]) -> str:
    return ((analysis or {}).get("metrics") or {}).get("community_method", "none")


def _user_prompt(communities: List[Dict[str, Any]], book_title: Optional[str]) -> str:
    lines: List[str] = []
    if book_title:
        lines.append(f"作品：《{book_title}》")
    lines.append("以下是各人物群体（按重要性排序），core 为群体核心人物：")
    for community in communities:
        members = "、".join(community.get("members", [])[:12])
        lines.append(f"- 群体{community.get('id')}（核心：{community.get('core', '')}）：{members}")
    lines.append("")
    lines.append(
        '请输出 JSON：{"factions": [{"id": 群体编号, "label": "阵营名", '
        '"role": "一句话定位", "summary": "两三句简介"}]}，'
        "factions 的 id 必须与输入群体编号一一对应。"
    )
    return "\n".join(lines)


def _fallback_faction(community: Dict[str, Any]) -> Dict[str, Any]:
    members = community.get("members", [])
    core = community.get("core") or (members[0] if members else "")
    top = "、".join(members[:5])
    summary = f"以{core}为核心的人物群体" if core else "一组关系紧密的人物"
    if top:
        summary += f"，主要成员包括{top}"
    summary += "。"
    return {
        "id": community.get("id"),
        "label": f"{core}一系" if core else f"势力{community.get('id', '')}",
        "role": f"围绕{core}形成的关系群体" if core else "关系紧密的人物群体",
        "summary": summary,
    }


def _merge(
    communities: List[Dict[str, Any]],
    data: Dict[str, Any],
    fallback: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """把 LLM 输出按编号对齐到各社区，缺失字段用确定性回退补齐。"""
    model_by_id = {
        str(item.get("id")): item
        for item in _as_list((data or {}).get("factions"))
        if isinstance(item, dict) and item.get("id") is not None
    }
    fallback_by_id = {str(item["id"]): item for item in fallback["factions"]}

    merged: List[Dict[str, Any]] = []
    for community in communities:
        key = str(community.get("id"))
        model = model_by_id.get(key, {})
        fb = fallback_by_id.get(key, {})
        members = community.get("members", [])
        merged.append(
            {
                "id": community.get("id"),
                "core": community.get("core", ""),
                "size": community.get("size", len(members)),
                "members": members,
                "label": _clean(model.get("label")) or fb.get("label", ""),
                "role": _clean(model.get("role")) or fb.get("role", ""),
                "summary": _clean(model.get("summary")) or fb.get("summary", ""),
            }
        )
    return merged


def _as_list(value: Any) -> List[Any]:
    return value if isinstance(value, list) else []


def _clean(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""
