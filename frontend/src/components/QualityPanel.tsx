import { Activity, AlertTriangle, GitBranch, Lightbulb, Wand2 } from "lucide-react";

import { QualityRadarChart } from "../charts";
import type { Draft, Project, QualityDebt, QualityReport } from "../types";

type QualityPanelProps = {
  project?: Project;
  reports: QualityReport[];
  drafts: Draft[];
  debt: QualityDebt | null;
  audit: Record<string, unknown> | null;
  onAudit: () => void | Promise<unknown>;
  onQuality: (chapterNo: number) => void | Promise<unknown>;
  onRevise: (chapterNo: number) => void | Promise<unknown>;
};

const DIMENSION_LABELS: Record<string, string> = {
  coherence: "情节连贯",
  character_consistency: "人物一致",
  pacing: "节奏爽点",
  prose: "文笔质量",
  theme_fit: "主题贴合",
  originality: "原创性"
};

export function QualityPanel({
  project,
  reports,
  drafts,
  debt,
  audit,
  onAudit,
  onQuality,
  onRevise
}: QualityPanelProps) {
  const recentDrafts = latestDrafts(drafts).slice(-5).reverse();
  return (
    <section className="panel">
      <div className="panelHead">
        <h2>{project ? `${project.title} · AI质检` : "AI质检"}</h2>
        <div className="actions">
          <button className="primary" onClick={() => onAudit()} disabled={!project}>
            <Activity size={16} /> 全局审计
          </button>
          {recentDrafts.map((draft) => (
            <button key={draft.id} className="secondary" onClick={() => onQuality(draft.chapter_no)}>
              第{draft.chapter_no}章
            </button>
          ))}
        </div>
      </div>
      {debt && <QualityDebtPanel debt={debt} onRevise={onRevise} />}
      {audit && <ForeshadowingPanel audit={audit} />}
      {audit && <JsonDetails title="全局连续性审计" data={audit} />}
      <div className="qualityGrid">
        {reports.map((report) => (
          <QualityCard key={report.id} report={report} />
        ))}
      </div>
      {!reports.length && <div className="empty">生成正文后会自动出现质检报告。</div>}
    </section>
  );
}

function QualityDebtPanel({ debt, onRevise }: { debt: QualityDebt; onRevise: (chapterNo: number) => void | Promise<unknown> }) {
  return (
    <section className="qualityDebtPanel">
      <div className="qualityDebtHead">
        <div>
          <h3>质量债务</h3>
          <span>门槛 {debt.threshold} 分</span>
        </div>
        <div className="qualityDebtMetrics">
          <span><b>{debt.summary.debt_count}</b> 待修</span>
          <span><b>{debt.summary.critical_count}</b> 严重</span>
          <span><b>{debt.summary.average_score || "--"}</b> 平均分</span>
        </div>
      </div>
      <div className="qualityDebtList">
        {debt.items.slice(0, 24).map((item) => (
          <div className={`qualityDebtRow ${item.severity}`} key={`${item.chapter_no}-${item.draft_id}`}>
            <div>
              <strong>第{item.chapter_no}章 · {item.score ?? "未质检"}</strong>
              <span>v{item.version} · {item.title || "未命名"}</span>
            </div>
            <p>{item.issues[0] || item.suggestions[0] || "缺少有效质检报告"}</p>
            <button className="iconButton" type="button" title="按质检报告自动修订" onClick={() => onRevise(item.chapter_no)}>
              <Wand2 size={16} />
            </button>
          </div>
        ))}
        {!debt.items.length && <div className="empty">当前章节均已达到质量门槛。</div>}
      </div>
    </section>
  );
}

function QualityCard({ report }: { report: QualityReport }) {
  const data = (report.report ?? {}) as Record<string, any>;
  const dimensions = (data.dimensions ?? {}) as Record<string, any>;
  const radarData = Object.entries(dimensions)
    .map(([key, value]) => {
      const score = typeof value === "object" && value ? Number(value.score) : Number(value);
      return {
        name: DIMENSION_LABELS[key] ?? key,
        score: Number.isFinite(score) ? score : 0,
        comment: typeof value === "object" && value ? String(value.comment ?? "") : ""
      };
    })
    .filter((item) => item.score > 0);
  const suggestions = Array.isArray(data.suggestions) ? data.suggestions : [];
  const issues = Array.isArray(data.issues) ? data.issues : [];

  return (
    <article className="qualityCard">
      <strong>第{report.chapter_no}章 · {report.score}分</strong>
      {radarData.length >= 3 && (
        <>
          <QualityRadarChart dimensions={radarData} />
          <div className="qualityDimensions">
            {radarData.map((item) => (
              <div key={item.name}>
                <strong>{item.name}：{item.score}</strong>
                {item.comment && <span>{item.comment}</span>}
              </div>
            ))}
          </div>
        </>
      )}
      {issues.length > 0 && (
        <section className="qualityNotes issues">
          <h5><AlertTriangle size={15} /> 问题</h5>
          <ul>{issues.map((item: string, index: number) => <li key={index}>{item}</li>)}</ul>
        </section>
      )}
      {suggestions.length > 0 && (
        <section className="qualityNotes suggestions">
          <h5><Lightbulb size={15} /> 修改建议</h5>
          <ul>{suggestions.map((item: string, index: number) => <li key={index}>{item}</li>)}</ul>
        </section>
      )}
      <JsonDetails title="查看完整 JSON" data={report.report} compact />
    </article>
  );
}

function ForeshadowingPanel({ audit }: { audit: Record<string, unknown> }) {
  const local = (audit.local_checks ?? {}) as Record<string, any>;
  const foreshadowing = (local.foreshadowing ?? {}) as Record<string, any>;
  const open = Array.isArray(foreshadowing.open) ? foreshadowing.open : [];
  const stale = Array.isArray(foreshadowing.stale) ? foreshadowing.stale : [];
  const resolvedCount = Number(foreshadowing.resolved_count ?? 0);
  if (!open.length && !resolvedCount) return null;

  return (
    <section className="foreshadowingPanel">
      <div className="foreshadowingHead">
        <h3><GitBranch size={17} /> 伏笔状态</h3>
        <div>
          <span>开放 <b>{foreshadowing.open_count ?? open.length}</b></span>
          <span>已回收 <b>{resolvedCount}</b></span>
          <span>陈旧 <b>{stale.length}</b></span>
        </div>
      </div>
      {open.length > 0 && (
        <div className="tableWrap">
          <table>
            <thead><tr><th>引入章</th><th>伏笔内容</th><th>回收方向</th><th>开放章数</th></tr></thead>
            <tbody>
              {open.map((item: any, index: number) => {
                const isStale = stale.some((value: any) => value.introduced_chapter === item.introduced_chapter && value.content === item.content);
                return (
                  <tr key={index} className={isStale ? "stale" : ""}>
                    <td>第{item.introduced_chapter ?? "?"}章</td>
                    <td>{item.content}</td>
                    <td>{item.payoff_hint}</td>
                    <td>{item.chapters_open ?? "-"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function JsonDetails({ title, data, compact = false }: { title: string; data: unknown; compact?: boolean }) {
  return (
    <details className={compact ? "qualityJson compact" : "qualityJson"}>
      <summary>{title}</summary>
      <pre>{JSON.stringify(data, null, 2)}</pre>
    </details>
  );
}

function latestDrafts(drafts: Draft[]) {
  const latest = new Map<number, Draft>();
  drafts.forEach((draft) => {
    const current = latest.get(draft.chapter_no);
    if (!current || draft.version > current.version || (draft.version === current.version && draft.id > current.id)) {
      latest.set(draft.chapter_no, draft);
    }
  });
  return Array.from(latest.values()).sort((left, right) => left.chapter_no - right.chapter_no);
}
