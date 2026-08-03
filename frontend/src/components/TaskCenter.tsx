import { Activity, ChevronDown, ChevronUp, CircleStop, RotateCcw } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { AnalysisRun, Job, SystemMetrics } from "../types";
import { formatHeartbeat, formatInteger, jobStatusLabel, jobTypeLabel } from "./JobStatus";

export type TaskJob = {
  job: Job;
  title?: string;
  onCancel: () => void;
  onRetry: () => void;
};

export type AnalysisTask = {
  run: AnalysisRun;
  title: string;
};

const terminalStates = new Set(["done", "failed", "cancelled", "interrupted"]);

export function TaskCenter({
  jobs,
  analyses,
  metrics
}: {
  jobs: TaskJob[];
  analyses: AnalysisTask[];
  metrics?: SystemMetrics | null;
}) {
  const [expanded, setExpanded] = useState(() => window.localStorage.getItem("writefast:task-center") === "open");
  const visibleJobs = useMemo(() => {
    const seen = new Set<string>();
    return jobs.filter(({ job }) => {
      if (seen.has(job.id)) return false;
      seen.add(job.id);
      return true;
    });
  }, [jobs]);
  const activeCount = visibleJobs.filter(({ job }) => !terminalStates.has(job.status)).length
    + analyses.filter(({ run }) => run.status === "running").length;
  const failedCount = visibleJobs.filter(({ job }) => ["failed", "interrupted"].includes(job.status)).length
    + analyses.filter(({ run }) => run.status === "failed").length;
  const lead = visibleJobs.find(({ job }) => !terminalStates.has(job.status));

  useEffect(() => {
    window.localStorage.setItem("writefast:task-center", expanded ? "open" : "closed");
  }, [expanded]);

  return (
    <section className={`taskCenter ${expanded ? "expanded" : "collapsed"}`} aria-label="全局任务中心">
      <button className="taskCenterSummary" type="button" onClick={() => setExpanded((value) => !value)} aria-expanded={expanded}>
        <span className={`taskPulse ${failedCount ? "failed" : activeCount ? "active" : "idle"}`}><Activity size={16} /></span>
        <span className="taskCenterCopy">
          <strong>任务中心</strong>
          <small>
            {lead
              ? `${lead.title || jobTypeLabel(lead.job.job_type)} · ${lead.job.message}`
              : activeCount
                ? `${activeCount} 个任务正在运行`
                : "当前没有运行中的长任务"}
          </small>
        </span>
        <span className="taskCenterCounters">
          {activeCount > 0 && <b>{activeCount} 运行中</b>}
          {failedCount > 0 && <b className="dangerText">{failedCount} 异常</b>}
          {metrics?.provider.last_request?.at && <small>模型最近成功 {formatTime(metrics.provider.last_request.at)}</small>}
        </span>
        {expanded ? <ChevronUp size={17} /> : <ChevronDown size={17} />}
      </button>

      {expanded && (
        <div className="taskCenterBody">
          {visibleJobs.map(({ job, title, onCancel, onRetry }) => (
            <article className={`taskCenterRow status-${job.status}`} key={job.id}>
              <div className="taskIdentity">
                <strong>{jobTypeLabel(job.job_type)}{title ? ` · ${title}` : ""}</strong>
                <span>{jobStatusLabel(job.status)} · 心跳 {formatHeartbeat(job.heartbeat_at)}</span>
              </div>
              <div className="taskProgress">
                <div><span style={{ width: `${Math.max(0, Math.min(100, job.progress))}%` }} /></div>
                <small>{job.progress}%</small>
              </div>
              <div className="taskFacts">
                {Number(job.checkpoint?.completed_chapters ?? 0) > 0 && <span>{Number(job.checkpoint?.completed_chapters)} 章</span>}
                {Number(job.checkpoint?.total_words ?? 0) > 0 && <span>{formatInteger(Number(job.checkpoint?.total_words))} 字</span>}
                <span>第 {job.attempts ?? 0} 次</span>
              </div>
              <div className="taskRowActions">
                {!terminalStates.has(job.status) && (
                  <button className="iconButton" title="取消任务" type="button" onClick={onCancel}><CircleStop size={16} /></button>
                )}
                {terminalStates.has(job.status) && ["failed", "cancelled", "interrupted"].includes(job.status) && job.resumable !== false && (
                  <button className="iconButton" title="重试任务" type="button" onClick={onRetry}><RotateCcw size={16} /></button>
                )}
              </div>
            </article>
          ))}
          {analyses.map(({ run, title }) => (
            <article className={`taskCenterRow status-${run.status}`} key={run.id}>
              <div className="taskIdentity">
                <strong>分层拆书 · {title}</strong>
                <span>{analysisStageLabel(run)} · {run.model || "未记录模型"}</span>
              </div>
              <div className="taskProgress">
                <div><span style={{ width: `${Math.max(0, Math.min(100, run.progress))}%` }} /></div>
                <small>{run.progress}%</small>
              </div>
              <div className="taskFacts">
                <span>{analysisSourceLabel(run.result_source)}</span>
                <span>{jobStatusLabel(run.status)}</span>
              </div>
            </article>
          ))}
          {!visibleJobs.length && !analyses.length && <p className="taskCenterEmpty">新的拆书、连续写作和抓取任务会集中显示在这里。</p>}
        </div>
      )}
    </section>
  );
}

function formatTime(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "--" : date.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
}

function analysisStageLabel(run: AnalysisRun) {
  const checkpointMessage = String(run.checkpoint?.stage_message ?? "").trim();
  if (checkpointMessage) return checkpointMessage;
  return ({
    queued: "等待分析",
    chunks: "文本分片",
    chapters: "章节精读",
    stories: "小故事归并",
    arcs: "分卷归并",
    final: "全书总结"
  } as Record<string, string>)[run.stage] ?? run.stage ?? "分析中";
}

function analysisSourceLabel(value: string) {
  return ({
    api: "API 精读",
    partial: "API 精读 + 本地归并",
    local_fallback: "本地兜底",
    demo: "演示结果",
    failed: "分析失败"
  } as Record<string, string>)[value] ?? (value || "来源待确认");
}
