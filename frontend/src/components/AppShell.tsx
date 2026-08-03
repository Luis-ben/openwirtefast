import * as Tooltip from "@radix-ui/react-tooltip";
import {
  Activity,
  BarChart3,
  BookOpen,
  Bot,
  Database,
  Home,
  Moon,
  Network,
  PenLine,
  RefreshCw,
  ServerCog,
  Sun
} from "lucide-react";
import type { ReactNode } from "react";
import type { AnalysisRun, Job, LlmStatus, SystemMetrics } from "../types";
import { pageMeta, type Tab, type VisualTheme } from "../app/navigation";
import { TaskCenter, type TaskJob } from "./TaskCenter";

const navGroups: Array<{
  label: string;
  items: Array<{ tab: Tab; label: string; icon: typeof Home }>;
}> = [
  { label: "总览", items: [{ tab: "home", label: "工作台", icon: Home }] },
  { label: "拆书", items: [{ tab: "books", label: "拆书库", icon: BookOpen }] },
  {
    label: "趋势",
    items: [
      { tab: "trends-overview", label: "趋势总览", icon: Network },
      { tab: "trends", label: "平台分析", icon: BarChart3 }
    ]
  },
  {
    label: "创作",
    items: [
      { tab: "studio", label: "创作室", icon: PenLine },
      { tab: "quality", label: "AI质检", icon: Activity }
    ]
  },
  { label: "系统", items: [{ tab: "settings", label: "API配置", icon: ServerCog }] }
];

export function AppShell({
  tab,
  theme,
  llm,
  busy,
  error,
  jobs,
  analyses,
  metrics,
  onNavigate,
  onThemeChange,
  onRefresh,
  onTestLlm,
  children
}: {
  tab: Tab;
  theme: VisualTheme;
  llm: LlmStatus | null;
  busy: string;
  error: string;
  jobs: TaskJob[];
  analyses: Array<{ run: AnalysisRun; title: string }>;
  metrics?: SystemMetrics | null;
  onNavigate: (tab: Tab) => void;
  onThemeChange: (theme: VisualTheme) => void;
  onRefresh: () => void;
  onTestLlm: () => void;
  children: ReactNode;
}) {
  const meta = pageMeta[tab];
  return (
    <Tooltip.Provider delayDuration={350}>
      <div className={`app theme-${theme}`}>
        <aside className="sidebar">
          <div className="brand">
            <Bot size={20} />
            <div>
              <strong>WriteFast</strong>
              <span>长篇小说生产控制台</span>
            </div>
          </div>
          <nav className="primaryNav" aria-label="主导航">
            {navGroups.map((group) => (
              <section className="navGroup" key={group.label}>
                <span className="navGroupLabel">{group.label}</span>
                {group.items.map((item) => {
                  const Icon = item.icon;
                  return (
                    <button
                      className={tab === item.tab ? "nav active" : "nav"}
                      key={item.tab}
                      type="button"
                      onClick={() => onNavigate(item.tab)}
                    >
                      <Icon size={17} />
                      <span>{item.label}</span>
                    </button>
                  );
                })}
              </section>
            ))}
          </nav>
          <div className="sidebarFooter">
            <button className="sidebarRefresh" type="button" onClick={onRefresh}>
              <RefreshCw size={15} /> 刷新数据
            </button>
            <button className={`modelStatus ${llm?.mode === "api" ? "online" : "fallback"}`} type="button" onClick={onTestLlm}>
              <span><Database size={15} /> 模型服务</span>
              <strong>{llm?.chat_model ?? "未配置"}</strong>
              <small>{llm?.mode === "api" ? `${llm.wire_api || "兼容协议"} · 已连接` : "演示或本地兜底"}</small>
            </button>
          </div>
        </aside>

        <main className="workspace">
          <header className="topbar">
            <div>
              <h1>{meta.title}</h1>
              <p>{meta.subtitle}</p>
            </div>
            <div className="topbarControls">
              {busy && <span className="busyStatus"><RefreshCw className="spin" size={15} /> {busy}</span>}
              <div className="themePicker" aria-label="界面主题">
                <Tooltip.Root>
                  <Tooltip.Trigger asChild>
                    <button className={theme === "atlas" ? "themeChoice active" : "themeChoice"} type="button" onClick={() => onThemeChange("atlas")}>
                      <Sun size={16} />
                    </button>
                  </Tooltip.Trigger>
                  <Tooltip.Portal><Tooltip.Content className="tooltipContent" sideOffset={6}>纸稿主题</Tooltip.Content></Tooltip.Portal>
                </Tooltip.Root>
                <Tooltip.Root>
                  <Tooltip.Trigger asChild>
                    <button className={theme === "nocturne" ? "themeChoice active" : "themeChoice"} type="button" onClick={() => onThemeChange("nocturne")}>
                      <Moon size={16} />
                    </button>
                  </Tooltip.Trigger>
                  <Tooltip.Portal><Tooltip.Content className="tooltipContent" sideOffset={6}>夜航主题</Tooltip.Content></Tooltip.Portal>
                </Tooltip.Root>
              </div>
            </div>
          </header>
          {error && <div className="alert" role="alert">{error}</div>}
          <TaskCenter jobs={jobs} analyses={analyses} metrics={metrics} />
          <div className="pageContent">{children}</div>
        </main>
      </div>
    </Tooltip.Provider>
  );
}

export type { Job };
