# Booker AI

面向中文长篇小说的拆书、趋势研究与连续创作工作台。

当前定位是可本地运行的工程原型，不是无人值守的生产系统。未配置 API Key 时，界面会明确显示“演示模式”；此时拆书和写作使用本地启发式结果，不能当作真实模型精读结论。

## 启动

```powershell
.\scripts\dev.ps1
```

- 前端：http://127.0.0.1:5174
- 后端文档：http://127.0.0.1:8010/docs

首次安装：

```powershell
.\scripts\install.ps1
```

## 模型与中转兼容

Booker 可连接 OpenAI 官方接口、OpenAI 兼容中转、Azure 风格网关以及本地兼容服务。设置页支持：

- `WIRE_API=auto|responses|chat_completions`：自动探测或固定 Responses / Chat Completions 协议。
- Base URL 可填写服务根地址、`/v1` 地址或完整的标准端点；系统会尝试根路径与 `/v1` 路径。
- `AUTH_MODE=bearer|api_key|x_api_key|both|none`：兼容 Bearer、`api-key`、`x-api-key` 和免鉴权本地服务。
- 中转不支持 `response_format` 或 `temperature` 时，会自动降级参数；返回文本支持 Responses 与 Chat Completions 常见结构。
- Embedding 可独立选择 OpenAI 兼容 API、本地 BGE-M3 或 `hash_ngram`，聊天中转没有向量接口时仍可拆书和检索。
- GPT-5 系列按长上下文模型调度：短书整书精读，超过安全预算后自动切换章节、故事单元、分卷、全书四级归纳。
- 调度同时估算输出复杂度，默认最多 6 章使用整书单轮；超时或网关 5xx 会在当前任务中自动降级为分层分析。
- 慢中转可设置 `LLM_JSON_MODE=prompt`，只用提示词约束 JSON；完成章节与 RAG 后的任务可从 78% 检查点恢复，不会因末级汇总失败而整书重算。
- `WRITER_AI_QUALITY_CHECK=false` 可让正文继续由模型生成、质检改用本地规则，适合单次延迟很高的中转。

真实密钥只写入被 Git 忽略的 `.env`，不要提交到仓库。

完整检查：

```powershell
.\scripts\check.ps1
```

## 核心架构

```text
上传 SHA-256 去重
        |
章节切分 -> 章节精读 -> 小故事合成 -> 分卷合成 -> 全书总审
        |          |             |           |
        +------ 事实/伏笔/人物/关系时间账本 ------+
                            |
             FTS5/BM25 + Chroma 向量 + RRF 融合
                            |
             带章节和片段引用的上下文编译器
                            |
             章纲 -> 正文 -> 记忆更新 -> AI 质检
```

长文不是一次塞给模型。系统按模型上下文与文本规模选择长上下文或分层模式；超长书采用 `章节 -> 小故事 -> 分卷 -> 全书` 多轮归纳，并把任务参数、进度、检查点和重试状态保存在 SQLite。

## 数据可信度

- 上传按 SHA-256 幂等去重，历史重复书只标记、不自动删除。
- 趋势快照分为 `live`、`imported`、`sample`、`failed`，内置样本不参与实时总览。
- 趋势数据记录平台、榜单、抓取方式、解析器版本、原始 HTML 路径和历史排名变化。
- 拆书记录模型模式、分析版本、源文件哈希和策略。
- 人物、关系、事实与伏笔支持置信度、证据和有效章节字段。
- 检索结果返回 `book_id/chapter_id/chunk_id`，可回查原文。

## Git 项目融合

项目通过适配器吸收以下开源方案，不整仓复制外部代码：

- [FlagEmbedding](https://github.com/FlagOpen/FlagEmbedding)：可选 BGE-M3 中文语义向量后端。
- [Crawl4AI](https://github.com/unclecode/crawl4ai)：静态榜单解析失败时的动态页面后端。
- [LangGraph](https://github.com/langchain-ai/langgraph)：任务状态、检查点、恢复和重试的架构参考；当前实现保持 SQLite 单机部署。
- [Chroma](https://github.com/chroma-core/chroma)：向量索引，与 SQLite FTS5/BM25 做 RRF 融合。

`NovelClaw`、`Vela`、`Novellis`、`InkMind` 用于创作流程参考：动态记忆、世界圣经、情节追踪、章节生成和质检闭环。部署或继续引入代码前，应再次核对具体版本和许可证。

可选增强依赖：

```powershell
.\.venv\Scripts\pip.exe install -r backend\requirements-optional.txt
```

BGE-M3 模型较大，建议先下载到本地，再配置：

```dotenv
EMBEDDING_BACKEND=bge_m3
EMBEDDING_MODEL_PATH=D:\models\bge-m3
```

## 技术栈

- 后端：FastAPI、SQLModel、SQLite、ChromaDB
- 前端：React、TypeScript、Vite、ECharts、Lucide
- AI：OpenAI 兼容 Chat/Embedding API，可选本地 BGE-M3
- 检索：SQLite FTS5 中文 n-gram BM25、向量检索、RRF 融合
- 工作流：SQLite 持久化队列、取消、重试、重启恢复

## 重要限制

- 公开网站可能有登录、反爬、动态渲染和使用条款限制。只采集公开榜单元数据，并遵守站点规则。
- 当前工作流适合单机；多实例部署需要把任务认领改为支持分布式锁的队列。
- SQLite 兼容迁移用于现有本地数据。正式多人部署前应迁移到 Alembic 管理。
- `main.tsx` 仍需继续按功能拆分，并补 Playwright 前端回归测试。

## 数据备份

本次 V3 迁移前备份保存在 `data/backups/`。兼容迁移是幂等的，启动时会自动检查字段、回填文件哈希和 FTS 索引。
