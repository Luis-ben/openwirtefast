from typing import Any, Dict, List, Optional, Tuple

from sqlmodel import Session, select

from .models import TrendSnapshot, WritingProject
from .utils import safe_json_loads


def project_market_reference(
    session: Session,
    project_id: int,
    trend_snapshot_id: Optional[int] = None,
) -> Dict[str, Any]:
    project = session.get(WritingProject, project_id)
    if not project:
        raise ValueError("Project not found.")

    snapshot = _get_snapshot(session, trend_snapshot_id)
    if not snapshot:
        return {
            "project_id": project_id,
            "snapshot": None,
            "trend_fit_score": 0,
            "matched_signals": [],
            "missing_signals": [],
            "writing_advice": ["暂无趋势快照。先在趋势雷达抓取榜单元数据、导入 CSV，或导入内置样本。"],
            "market_signals": {},
        }

    analysis = safe_json_loads(snapshot.analysis_json, {})
    raw_items = safe_json_loads(snapshot.raw_json, [])
    project_text = _project_text(project)
    signals = _signals_from_analysis(analysis)
    matched, missing = _match_signals(project_text, signals)
    score = _score(matched, signals)
    advice = _writing_advice(project, analysis, matched, missing)

    return {
        "project_id": project_id,
        "snapshot": {
            "id": snapshot.id,
            "source": snapshot.source,
            "captured_at": snapshot.captured_at.isoformat(),
            "sample_size": analysis.get("sample_size", len(raw_items)),
        },
        "trend_fit_score": score,
        "matched_signals": matched,
        "missing_signals": missing[:12],
        "writing_advice": advice,
        "market_signals": {
            "top_categories": analysis.get("top_categories", []),
            "top_tags": analysis.get("top_tags", []),
            "keywords": analysis.get("keywords", []),
            "title_patterns": analysis.get("title_patterns", []),
            "reader_hooks": analysis.get("reader_hooks", []),
            "creation_angles": analysis.get("creation_angles", []),
            "market_reading": analysis.get("market_reading", []),
            "note": analysis.get("note", ""),
        },
    }


def _get_snapshot(session: Session, snapshot_id: Optional[int]) -> Optional[TrendSnapshot]:
    if snapshot_id:
        return session.get(TrendSnapshot, snapshot_id)
    return session.exec(select(TrendSnapshot).order_by(TrendSnapshot.captured_at.desc())).first()


def _project_text(project: WritingProject) -> str:
    return "\n".join(
        [
            project.title,
            project.genre,
            project.audience,
            project.protagonist,
            project.requirements,
            project.taboo,
            project.bible,
            project.outline,
        ]
    )


def _signals_from_analysis(analysis: Dict[str, Any]) -> List[str]:
    signals: List[str] = []
    for key in ["keywords", "title_patterns", "reader_hooks"]:
        values = analysis.get(key, [])
        if isinstance(values, list):
            signals.extend(str(item) for item in values if item)
    for key in ["top_categories", "top_tags"]:
        values = analysis.get(key, [])
        if isinstance(values, list):
            for item in values:
                if isinstance(item, (list, tuple)) and item:
                    signals.append(str(item[0]))
                elif isinstance(item, str):
                    signals.append(item)
    return _dedupe([signal for signal in signals if len(signal.strip()) >= 2])[:36]


def _match_signals(project_text: str, signals: List[str]) -> Tuple[List[str], List[str]]:
    matched: List[str] = []
    missing: List[str] = []
    for signal in signals:
        if signal and signal in project_text:
            matched.append(signal)
        else:
            missing.append(signal)
    return matched, missing


def _score(matched: List[str], signals: List[str]) -> int:
    if not signals:
        return 0
    baseline = 35 if matched else 20
    ratio = len(matched) / max(1, min(len(signals), 18))
    return min(95, int(baseline + ratio * 60))


def _writing_advice(
    project: WritingProject,
    analysis: Dict[str, Any],
    matched: List[str],
    missing: List[str],
) -> List[str]:
    advice: List[str] = []
    hooks = analysis.get("reader_hooks", [])
    angles = analysis.get("creation_angles", [])
    readings = analysis.get("market_reading", [])
    if matched:
        advice.append(f"已命中趋势信号：{'、'.join(matched[:6])}，后续章节要保持原创表达和阶段兑现。")
    if missing:
        advice.append(f"可考虑补强：{'、'.join(missing[:6])}，但只作为高层题材信号，不复刻榜单作品设定。")
    if isinstance(hooks, list) and hooks:
        advice.append(f"读者钩子优先级：{'、'.join(str(item) for item in hooks[:5])}。")
    if isinstance(angles, list):
        advice.extend(str(item) for item in angles[:2])
    if isinstance(readings, list):
        advice.extend(str(item) for item in readings[:2])
    if project.taboo:
        advice.append(f"生成时仍需避开项目禁忌：{project.taboo[:120]}")
    return _dedupe(advice)[:8]


def _dedupe(items: List[str]) -> List[str]:
    seen = set()
    output = []
    for item in items:
        normalized = item.strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            output.append(normalized)
    return output
