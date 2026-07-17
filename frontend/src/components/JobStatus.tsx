import { CircleStop, PenLine, RotateCcw } from "lucide-react";

import type { Job, ProjectBoard } from "../types";

type MarathonControlProps = {
  job: Job | null;
  board: ProjectBoard | null;
  targetWords: number;
  minimumChapter: number;
  maxChapter: number;
  auditEvery: number;
  onTargetWords: (value: number) => void;
  onMinimumChapter: (value: number) => void;
  onMaxChapter: (value: number) => void;
  onAuditEvery: (value: number) => void;
  onStart: () => void;
  onCancel: () => void;
  onRetry: () => void;
  active: boolean;
};

export function MarathonControl({
  job,
  board,
  targetWords,
  minimumChapter,
  maxChapter,
  auditEvery,
  onTargetWords,
  onMinimumChapter,
  onMaxChapter,
  onAuditEvery,
  onStart,
  onCancel,
  onRetry,
  active
}: MarathonControlProps) {
  const checkpoint = job?.checkpoint ?? {};
  const completed = Number(checkpoint.completed_chapters ?? board?.metrics.draft_count ?? 0);
  const currentChapter = Number(checkpoint.chapter_no ?? board?.metrics.next_chapter ?? 1);
  const totalWords = Number(checkpoint.total_words ?? board?.metrics.total_words ?? 0);
  const failures = Number(checkpoint.failure_count ?? 0);
  const retryableTerminal = Boolean(
    job && ["failed", "cancelled", "interrupted"].includes(job.status) && job.resumable !== false
  );
  return (
    <section className="marathonControl">
      <div className="marathonHead">
        <div>
          <h3>长篇马拉松</h3>
          <span>{job ? jobStatusLabel(job.status) : "未启动"}</span>
        </div>
        <div className="marathonActions">
          {active ? (
            <button className="iconButton" title="取消长篇任务" type="button" onClick={onCancel}>
              <CircleStop size={17} />
            </button>
          ) : retryableTerminal ? (
            <button className="iconButton" title="重试长篇任务" type="button" onClick={onRetry}>
              <RotateCcw size={17} />
            </button>
          ) : (
            <button className="primary" type="button" onClick={onStart}>
              <PenLine size={16} /> 启动
            </button>
          )}
        </div>
      </div>
      <div className="marathonMetrics">
        <span><b>{completed}</b> 已完成章节</span>
        <span><b>{formatInteger(totalWords)}</b> 累计字数</span>
        <span><b>{currentChapter}</b> 当前章节</span>
        <span><b>{job?.attempts ?? 0}</b> 请求轮次</span>
        <span><b>{failures}</b> 自动重试</span>
        <span><b>{formatHeartbeat(job?.heartbeat_at)}</b> 最近心跳</span>
      </div>
      <div className="marathonProgress">
        <progress value={job?.progress ?? board?.metrics.word_completion ?? 0} max={100} />
        <span>{job?.progress ?? board?.metrics.word_completion ?? 0}%</span>
      </div>
      <div className="marathonFields">
        <label><span>目标字数</span><input type="number" min={10000} step={10000} value={targetWords} disabled={active} onChange={(event) => onTargetWords(Number(event.target.value))} /></label>
        <label><span>最少章节</span><input type="number" min={1} max={2000} value={minimumChapter} disabled={active} onChange={(event) => onMinimumChapter(Number(event.target.value))} /></label>
        <label><span>最多章节</span><input type="number" min={minimumChapter} max={2000} value={maxChapter} disabled={active} onChange={(event) => onMaxChapter(Number(event.target.value))} /></label>
        <label><span>审计间隔</span><input type="number" min={0} max={100} value={auditEvery} disabled={active} onChange={(event) => onAuditEvery(Number(event.target.value))} /></label>
      </div>
      {job?.error && ["failed", "interrupted"].includes(job.status) && (
        <details className="jobError"><summary>失败详情</summary><pre>{job.error}</pre></details>
      )}
    </section>
  );
}

export function JobBanner({ job, onCancel, onRetry }: { job: Job; onCancel: () => void; onRetry: () => void }) {
  const terminal = ["done", "failed", "cancelled", "interrupted"].includes(job.status);
  const completed = Number(job.checkpoint?.completed_chapters ?? 0);
  const words = Number(job.checkpoint?.total_words ?? 0);
  return (
    <div className={job.status === "failed" || job.status === "interrupted" ? "job failed" : "job"}>
      <div>
        <strong>{jobTypeLabel(job.job_type)}</strong>
        <span>{job.message}</span>
        <small>{completed ? `${completed} 章 · ${formatInteger(words)} 字 · ` : ""}第 {job.attempts ?? 0} 次 · 心跳 {formatHeartbeat(job.heartbeat_at)}</small>
      </div>
      <progress value={job.progress} max={100} />
      <span>{job.progress}%</span>
      <div className="jobActions">
        {!terminal && <button className="iconButton" title="取消任务" onClick={onCancel} type="button"><CircleStop size={16} /></button>}
        {terminal && ["failed", "cancelled", "interrupted"].includes(job.status) && job.resumable !== false && (
          <button className="iconButton" title="重试任务" onClick={onRetry} type="button"><RotateCcw size={16} /></button>
        )}
      </div>
    </div>
  );
}

export function jobTypeLabel(value: string) {
  return ({
    novel_marathon: "长篇马拉松",
    analyze_book: "分层拆书",
    book_analysis: "分层拆书",
    continue_writing: "连续写作",
    auto_write: "自动写作",
    trend_fetch: "趋势抓取",
    revise_chapter: "章节质量修订",
    restore_draft: "恢复正文版本"
  } as Record<string, string>)[value] ?? value;
}

export function jobStatusLabel(value: string) {
  return ({ queued: "排队中", running: "生成中", done: "已完成", failed: "失败", cancelled: "已取消", interrupted: "已中断" } as Record<string, string>)[value] ?? value;
}

export function formatInteger(value: number) {
  return Number.isFinite(value) ? Math.max(0, Math.round(value)).toLocaleString("zh-CN") : "0";
}

export function formatHeartbeat(value?: string | null) {
  if (!value) return "--";
  const date = new Date(value.endsWith("Z") || /[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`);
  if (Number.isNaN(date.getTime())) return "--";
  return date.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}
