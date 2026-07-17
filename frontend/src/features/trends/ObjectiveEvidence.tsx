import { AlertTriangle, CalendarClock, CheckCircle2, Database, Layers3, ShieldCheck } from "lucide-react";
import type { TrendSnapshot } from "../../types";

export type TrendEvidence = {
  sampleCount: number;
  platformCount: number;
  capturedAt: string;
  ageDays: number;
  validSource: boolean;
  canInferTrend: boolean;
  canClaimCrossPlatform: boolean;
  confidence: "低" | "中" | "高";
  scope: string;
};

export function buildTrendEvidence(snapshot: TrendSnapshot | null): TrendEvidence {
  const items = snapshot?.items ?? [];
  const analysis = snapshot?.analysis ?? {};
  const sampleCount = Number(analysis.sample_size ?? snapshot?.item_count ?? items.length ?? 0);
  const platforms = new Set(
    items.map((item) => String(item.platform || snapshot?.platform || "").trim()).filter(Boolean)
  );
  if (!platforms.size && snapshot?.platform) platforms.add(snapshot.platform);
  const capturedDate = snapshot?.captured_at ? new Date(snapshot.captured_at) : null;
  const ageDays = capturedDate && !Number.isNaN(capturedDate.getTime())
    ? Math.max(0, Math.floor((Date.now() - capturedDate.getTime()) / 86_400_000))
    : 999;
  const validSource = Boolean(
    snapshot
    && snapshot.status !== "failed"
    && !["failed", "sample"].includes(snapshot.data_kind || "")
  );
  const canInferTrend = validSource && sampleCount >= 30 && ageDays <= 30;
  const canClaimCrossPlatform = canInferTrend && platforms.size >= 2;
  const confidence: TrendEvidence["confidence"] = !canInferTrend
    ? "低"
    : sampleCount >= 100 && platforms.size >= 2 && ageDays <= 7
      ? "高"
      : "中";
  return {
    sampleCount,
    platformCount: platforms.size,
    capturedAt: snapshot?.captured_at ?? "",
    ageDays,
    validSource,
    canInferTrend,
    canClaimCrossPlatform,
    confidence,
    scope: canClaimCrossPlatform ? "跨平台趋势" : canInferTrend ? "单平台趋势" : "描述性样本"
  };
}

export function ObjectiveEvidence({ snapshot }: { snapshot: TrendSnapshot }) {
  const evidence = buildTrendEvidence(snapshot);
  return (
    <section className="evidenceStrip" aria-label="趋势证据质量">
      <div className="evidenceItem">
        <Database size={15} />
        <span><small>样本</small><strong>N={evidence.sampleCount}</strong></span>
      </div>
      <div className="evidenceItem">
        <Layers3 size={15} />
        <span><small>覆盖</small><strong>{evidence.platformCount} 个平台</strong></span>
      </div>
      <div className="evidenceItem">
        <CalendarClock size={15} />
        <span><small>抓取时间</small><strong>{formatCaptured(evidence.capturedAt)}</strong></span>
      </div>
      <div className="evidenceItem">
        {evidence.validSource ? <CheckCircle2 size={15} /> : <AlertTriangle size={15} />}
        <span><small>来源状态</small><strong>{evidence.validSource ? "有效" : "不参与结论"}</strong></span>
      </div>
      <div className={`evidenceConfidence confidence-${evidence.confidence}`}>
        <ShieldCheck size={15} />
        <span><small>可信度</small><strong>{evidence.confidence} · {evidence.scope}</strong></span>
      </div>
    </section>
  );
}

export function InsufficientEvidence({ evidence }: { evidence: TrendEvidence }) {
  const reasons = [
    evidence.sampleCount < 30 ? `当前 N=${evidence.sampleCount}，正式判断至少需要 30 条` : "",
    !evidence.validSource ? "演示、失败或不可验证来源不参与结论" : "",
    evidence.ageDays > 30 ? `数据距今 ${evidence.ageDays} 天，已超过 30 天有效期` : ""
  ].filter(Boolean);
  return (
    <div className="insufficientEvidence">
      <AlertTriangle size={19} />
      <div>
        <strong>样本不足，暂不生成趋势图与创作结论</strong>
        <p>{reasons.join("；") || "当前数据只适合做描述性统计。"}</p>
        <small>榜单明细仍保留，补充样本后会自动开放图表与推断。</small>
      </div>
    </div>
  );
}

function formatCaptured(value: string) {
  if (!value) return "未记录";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "未记录"
    : date.toLocaleString("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}
