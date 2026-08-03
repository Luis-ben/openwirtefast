# WriteFast

WriteFast is a local-first AI workspace for Chinese long-form fiction. It supports book analysis, story planning, structured memory, chapter drafting, revision workflows, and OpenAI-compatible model providers.

This branch is an independent implementation built from the project in this repository. It does not contain OpenWrite source code, binaries, visual assets, account systems, license logic, or bypass tooling, and is not affiliated with OpenWrite.

## Release Quick Start

```powershell
Copy-Item .env.example .env
.\scripts\install.ps1
.\scripts\dev.ps1
```

- Web app: `http://127.0.0.1:5174`
- API docs: `http://127.0.0.1:8010/docs`
- Container deployment: `docker compose up --build`, then open `http://127.0.0.1:8080`

See `CLEAN_ROOM_NOTICE.md`, `CONTRIBUTING.md`, and `SECURITY.md` before publishing or extending the project.

## Existing Technical Notes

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

WriteFast 可连接 OpenAI 官方接口、OpenAI 兼容中转、Azure 风格网关以及本地兼容服务。设置页支持：

- `WIRE_API=auto|responses|chat_completions`：自动探测或固定 Responses / Chat Completions 协议。
- Base URL 可填写服务根地址、`/v1` 地址或完整的标准端点；系统会尝试根路径与 `/v1` 路径。
- `AUTH_MODE=bearer|api_key|x_api_key|both|none`：兼容 Bearer、`api-key`、`x-api-key` 和免鉴权本地服务。
- 中转不支持 `response_format` 或 `temperature` 时，会自动降级参数；返回文本支持 Responses 与 Chat Completions 常见结构。
- `WIRE_API=auto` 在中转返回协议类 `424` 时也会尝试 Responses，设置页会显示真实模型请求次数、失败数、延迟和最近状态。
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

- 每次拆书是独立 `AnalysisRun`：新版本完成前不会覆盖旧成功报告，可查看、恢复和切换历史版本。
- 百万字拆书任务默认允许 10,000 次持久化恢复尝试，可通过 `BOOK_ANALYSIS_MAX_ATTEMPTS` 调整；成功检查点会复用，不会每次从第一章重算。
- 写作先按目标章节数生成 `全书 -> 分卷 -> 大故事` 蓝图，再在写到当前章节时按需生成 3-8 章小故事窗口和场景执行卡。
- 章纲保存入章/出章状态、质量分和场景结果；正文、记忆账本与质检在同一事务提交，低分章节标记为 `needs_revision`。
- 质量债务按最新正文版本聚合；章节可根据旧稿和质检报告执行 1-3 轮定向修订，分数回退时恢复最佳版本。历史正文可恢复为新版本，并重新计算事实、关系、伏笔与质检。
- 项目详情只加载最近 80 章，旧章节按章节号取回完整版本，百万字正文不会一次传到浏览器。

## 数据可信度

- 上传按 SHA-256 幂等去重，历史重复书只标记、不自动删除。
- 趋势快照分为 `live`、`imported`、`sample`、`failed`，内置样本不参与实时总览。
- 趋势数据记录平台、榜单、抓取方式、解析器版本、原始 HTML 路径和历史排名变化。
- 趋势抓取仅允许预置平台域名，重定向也逐次校验；可按 `TREND_POLL_INTERVAL_MINUTES` 在后台刷新公开榜单元数据。
- 趋势响应按页面声明的中文编码解码；缺失题材会依次使用解析器、标题/简介规则和显式标记的平台兜底，总览展示每个定时来源的正常、过期、失败或未成功状态。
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
- `main.tsx` 仍需继续按功能拆分；质检与任务状态已拆成独立组件。当前 Playwright 覆盖桌面创作室、趋势图表像素、移动端横向溢出，以及上传、拆书任务、章节修订和版本恢复主流程。

## 数据备份

启动迁移前使用 SQLite Online Backup API 生成一致性快照，定时备份和手动备份也保存在 `data/backups/`。默认保留 16 份，可通过 `BACKUP_INTERVAL_HOURS` 和 `BACKUP_RETENTION_COUNT` 调整。兼容迁移是幂等的，启动时会检查字段、回填分析版本、章节目标、文件哈希和 FTS 索引。

运行状态接口：

- `GET /api/system/metrics`：API 请求、模型请求、供应商实际返回的 token 用量和后台维护状态。
- `GET|POST /api/system/backups`：查看或创建数据库在线备份。
- `GET /api/trends/scheduler`：趋势刷新计划与最近执行状态。
- `GET /api/projects/{id}/quality-debt`：按最新正文版本查看质量债务。
- `POST /api/projects/{id}/chapters/{chapter}/revision-job`：持久化章节修订任务。
- `POST /api/projects/{id}/chapters/{chapter}/restore-job`：恢复历史正文为新的当前版本。
