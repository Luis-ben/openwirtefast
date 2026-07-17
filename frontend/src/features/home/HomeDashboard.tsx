import { AlertTriangle, ArrowRight, BookOpen, CheckCircle2, FileWarning, Gauge, PenLine, Radio, Workflow } from "lucide-react";
import type { AnalysisRun, Book, Job, LlmStatus, MarketReference, Project, ProjectBoard, QualityDebt, QualityReport, SystemMetrics, TrendOverview, TrendSnapshot } from "../../types";
import type { Tab } from "../../app/navigation";
import { formatInteger } from "../../components/JobStatus";

export function HomeDashboard({
  books,
  trends,
  projects,
  project,
  board,
  market,
  llm,
  reports,
  qualityDebt,
  trendOverview,
  jobs,
  analysisRun,
  metrics,
  onOpen
}: {
  books: Book[];
  trends: TrendSnapshot[];
  projects: Project[];
  project?: Project;
  board: ProjectBoard | null;
  market: MarketReference | null;
  llm: LlmStatus | null;
  reports: QualityReport[];
  qualityDebt: QualityDebt | null;
  trendOverview: TrendOverview | null;
  jobs: Job[];
  analysisRun?: AnalysisRun;
  metrics?: SystemMetrics | null;
  onOpen: (tab: Tab) => void;
}) {
  const activeJobs = jobs.filter((job) => ["queued", "running"].includes(job.status)).length + (analysisRun?.status === "running" ? 1 : 0);
  const failedSources = trends.filter((trend) => trend.status === "failed" || trend.data_kind === "failed").length;
  const debtCount = qualityDebt?.summary.debt_count ?? 0;
  const criticalCount = qualityDebt?.summary.critical_count ?? 0;
  const writtenWords = board?.metrics.total_words ?? 0;
  const targetWords = project?.target_words || board?.metrics.target_words || 0;
  const progress = targetWords ? Math.min(100, Math.round((writtenWords / targetWords) * 100)) : 0;
  const latestScore = reports[0]?.score ?? 0;
  const platformCount = trendOverview?.platforms.length ?? new Set(trends.map((item) => item.platform).filter(Boolean)).size;
  const sampleCount = trendOverview?.item_count ?? trends.reduce((sum, item) => sum + Number(item.item_count ?? item.items?.length ?? 0), 0);
  const recentProjects = [...projects].slice(0, 6);
  const issues = [
    criticalCount ? { level: "danger", title: `${criticalCount} 个严重质量问题`, detail: "优先检查人物状态、因果和上下文冲突。", tab: "quality" as Tab } : null,
    debtCount ? { level: "warning", title: `${debtCount} 章待修订`, detail: `最近质检 ${latestScore || "--"} 分。`, tab: "quality" as Tab } : null,
    failedSources ? { level: "warning", title: `${failedSources} 个趋势来源失败`, detail: "失败和过期数据不会进入正式结论。", tab: "trends-overview" as Tab } : null,
    analysisRun?.status === "running" ? { level: "info", title: `拆书运行 ${analysisRun.progress}%`, detail: analysisRun.stage || "正在执行章节精读。", tab: "books" as Tab } : null
  ].filter(Boolean) as Array<{ level: string; title: string; detail: string; tab: Tab }>;

  return (
    <section className="dashboard">
      <div className="dashboardKpis">
        <DashboardMetric icon={<Radio size={17} />} label="运行任务" value={String(activeJobs)} hint={`${metrics?.maintenance.workers_running ?? 0} 个后台工作器`} tone={activeJobs ? "info" : "neutral"} />
        <DashboardMetric icon={<PenLine size={17} />} label="项目正文" value={formatInteger(writtenWords)} hint={targetWords ? `目标 ${formatInteger(targetWords)} 字` : "尚未设置目标"} />
        <DashboardMetric icon={<FileWarning size={17} />} label="质量债务" value={String(debtCount)} hint={criticalCount ? `${criticalCount} 个严重问题` : "暂无严重问题"} tone={debtCount ? "warning" : "success"} />
        <DashboardMetric icon={<Gauge size={17} />} label="趋势证据" value={formatInteger(sampleCount)} hint={`${platformCount} 个平台 · ${failedSources} 个失败来源`} />
      </div>

      <div className="dashboardGrid">
        <section className="dashboardSection projectProgressSection">
          <header className="sectionHeader">
            <div>
              <span className="sectionEyebrow">当前项目</span>
              <h2>{project?.title ?? "尚未选择写作项目"}</h2>
            </div>
            <button className="secondary" type="button" onClick={() => onOpen("studio")}>打开项目 <ArrowRight size={15} /></button>
          </header>
          {project ? (
            <>
              <div className="projectProgressSummary">
                <strong>{progress}%</strong>
                <div>
                  <span>正文进度</span>
                  <div className="linearProgress"><span style={{ width: `${progress}%` }} /></div>
                </div>
              </div>
              <dl className="projectFacts">
                <div><dt>下一章</dt><dd>第 {board?.metrics.next_chapter ?? 1} 章</dd></div>
                <div><dt>已完成</dt><dd>{board?.metrics.draft_count ?? 0} 章</dd></div>
                <div><dt>开放伏笔</dt><dd>{board?.metrics.open_clue_count ?? 0}</dd></div>
                <div><dt>趋势贴合</dt><dd>{market ? `${market.trend_fit_score} 分` : "未评估"}</dd></div>
              </dl>
              <p className="projectSummary">{project.outline || "项目已有基本信息，尚未生成全书大纲。"}</p>
            </>
          ) : (
            <EmptyDashboard text="先在创作室建立项目，再生成圣经、大纲和章节正文。" action="进入创作室" onClick={() => onOpen("studio")} />
          )}
        </section>

        <section className="dashboardSection attentionSection">
          <header className="sectionHeader">
            <div>
              <span className="sectionEyebrow">待处理</span>
              <h2>需要关注</h2>
            </div>
            <span className={`statusBadge ${issues.length ? "warning" : "success"}`}>{issues.length ? `${issues.length} 项` : "正常"}</span>
          </header>
          <div className="attentionList">
            {issues.map((issue) => (
              <button key={issue.title} type="button" onClick={() => onOpen(issue.tab)}>
                <span className={`attentionIcon ${issue.level}`}>
                  {issue.level === "danger" || issue.level === "warning" ? <AlertTriangle size={16} /> : <Workflow size={16} />}
                </span>
                <span><strong>{issue.title}</strong><small>{issue.detail}</small></span>
                <ArrowRight size={15} />
              </button>
            ))}
            {!issues.length && (
              <div className="healthyState"><CheckCircle2 size={18} /><span><strong>没有阻塞项</strong><small>运行任务、数据来源和质检债务均无异常。</small></span></div>
            )}
          </div>
        </section>

        <section className="dashboardSection recentProjectsSection">
          <header className="sectionHeader">
            <div>
              <span className="sectionEyebrow">最近项目</span>
              <h2>创作进度</h2>
            </div>
            <span className="muted">共 {projects.length} 个</span>
          </header>
          <div className="dashboardTableWrap">
            <table className="dashboardTable">
              <thead><tr><th>项目</th><th>题材</th><th>状态</th><th>目标</th></tr></thead>
              <tbody>
                {recentProjects.map((item) => (
                  <tr key={item.id} onClick={() => onOpen("studio")}>
                    <td><strong>{item.title}</strong><small>{item.protagonist || "主角待定"}</small></td>
                    <td>{item.genre || "未设置"}</td>
                    <td><span className={`statusBadge ${item.status === "writing" ? "info" : "neutral"}`}>{item.status}</span></td>
                    <td>{formatInteger(item.target_words || 0)} 字</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!recentProjects.length && <EmptyDashboard text="暂无项目。" action="创建项目" onClick={() => onOpen("studio")} />}
          </div>
        </section>

        <section className="dashboardSection assetsSection">
          <header className="sectionHeader">
            <div>
              <span className="sectionEyebrow">内容资产</span>
              <h2>拆书与模型</h2>
            </div>
          </header>
          <div className="assetRows">
            <button type="button" onClick={() => onOpen("books")}>
              <BookOpen size={17} /><span><strong>{books.length} 本授权文本</strong><small>{analysisRun ? `${analysisRun.progress}% · ${analysisRun.stage}` : "查看分析版本与证据"}</small></span><ArrowRight size={15} />
            </button>
            <button type="button" onClick={() => onOpen("settings")}>
              <Gauge size={17} /><span><strong>{llm?.chat_model ?? "模型未配置"}</strong><small>{llm?.mode === "api" ? `${llm.wire_api || "兼容协议"} · API 在线` : "当前使用演示或本地兜底"}</small></span><ArrowRight size={15} />
            </button>
          </div>
        </section>
      </div>
    </section>
  );
}

function DashboardMetric({ icon, label, value, hint, tone = "neutral" }: { icon: React.ReactNode; label: string; value: string; hint: string; tone?: string }) {
  return (
    <article className={`dashboardMetric tone-${tone}`}>
      <span>{icon}</span>
      <div><small>{label}</small><strong>{value}</strong><p>{hint}</p></div>
    </article>
  );
}

function EmptyDashboard({ text, action, onClick }: { text: string; action: string; onClick: () => void }) {
  return <div className="dashboardEmpty"><p>{text}</p><button className="secondary" type="button" onClick={onClick}>{action}</button></div>;
}
