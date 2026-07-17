export type Tab = "home" | "books" | "trends" | "trends-overview" | "studio" | "quality" | "settings";
export type VisualTheme = "atlas" | "nocturne";

export const pageMeta: Record<Tab, { title: string; subtitle: string }> = {
  home: {
    title: "工作台",
    subtitle: "查看运行任务、待处理问题、项目进度与最近资产。"
  },
  books: {
    title: "拆书库",
    subtitle: "管理授权文本、分析版本、章节证据与可复用文风 Skill。"
  },
  trends: {
    title: "平台分析",
    subtitle: "抓取或导入榜单数据，在样本门槛内分析单个平台。"
  },
  "trends-overview": {
    title: "趋势总览",
    subtitle: "比较平台覆盖、题材变化、关键词与来源健康度。"
  },
  studio: {
    title: "创作室",
    subtitle: "从灵感规划到章纲、正文、记忆和质量闭环。"
  },
  quality: {
    title: "质量中心",
    subtitle: "集中处理连续性、人物动机、节奏和待修章节。"
  },
  settings: {
    title: "系统设置",
    subtitle: "配置模型协议、生成参数、检索、备份与运行状态。"
  }
};

export function parseTab(value: string | null): Tab {
  return value === "books" || value === "trends" || value === "trends-overview" || value === "studio" || value === "quality" || value === "settings"
    ? value
    : "home";
}

export function parseTheme(value: string | null): VisualTheme {
  return value === "nocturne" || value === "night" ? "nocturne" : "atlas";
}
