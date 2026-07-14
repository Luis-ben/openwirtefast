# Booker 开源技术选型记录

调研日期：2026-07-14。以下结论基于仓库元数据、README 和许可证文件；接入前仍需锁定具体版本并再次核验许可证。

## 直接采用或保留适配器

| 项目 | 许可证 | Booker 用途 | 决策 |
| --- | --- | --- | --- |
| [FlagEmbedding](https://github.com/FlagOpen/FlagEmbedding) | MIT | BGE-M3 中文 dense/sparse/multi-vector 检索 | 保留可选本地适配器，不强制下载大模型 |
| [Chroma](https://github.com/chroma-core/chroma) | Apache-2.0 | 单机向量存储 | 与 SQLite FTS5 并存，按项目和嵌入版本隔离集合 |
| [Crawl4AI](https://github.com/unclecode/crawl4ai) | Apache-2.0 | 动态榜单页面兜底 | 仅采集公开元数据，静态解析优先 |
| [LongWriter](https://github.com/THUDM/LongWriter) | Apache-2.0 | AgentWrite 的 `plan -> 分段 write` 长输出模式 | 吸收规划后分段生成方法，不引入训练代码 |

## 架构吸收，不整仓引入

| 项目 | 许可证 | 可借鉴能力 | Booker 取舍 |
| --- | --- | --- | --- |
| [Graphiti](https://github.com/getzep/graphiti) | Apache-2.0 | 实体、关系、事实的时间有效范围与来源 | 先在现有 SQLModel 账本实现；需要图数据库时再加适配器 |
| [HippoRAG](https://github.com/OSU-NLP-Group/HippoRAG) | MIT | 关联检索、多跳检索、长期记忆 | 借鉴图扩散和证据组合；当前单机版用 FTS/向量/关系图 RRF |
| [GraphRAG](https://github.com/microsoft/graphrag) | MIT | 文档实体关系抽取、社区摘要和全局查询 | 百万字全局分析可参考，但默认索引成本高，不作为必选依赖 |
| [LightRAG](https://github.com/HKUDS/LightRAG) | MIT | 双层实体/关系检索、引用和可插拔存储 | 借鉴检索模式和引用契约，不替换 Booker 的创作状态账本 |
| [LangGraph](https://github.com/langchain-ai/langgraph) | MIT | 状态图、检查点、中断和恢复 | 保留兼容的任务状态契约；单机版暂用 SQLite 队列减少部署复杂度 |

## 小说产品参考

| 项目 | 许可证情况 | 借鉴点 | 限制 |
| --- | --- | --- | --- |
| [AI_NovelGenerator](https://github.com/YILING0013/AI_NovelGenerator) | AGPL-3.0 | 章节目录、章纲、正文、定稿、向量库和一致性检查 | 只研究流程，不复制代码 |
| [tianming-novel-ai-writer](https://github.com/zy-zmc/tianming-novel-ai-writer) | README 声称 MIT，但主分支许可证文件未找到 | 四层规划、章节变更声明、事实快照、伏笔状态和生成门禁 | 许可证未完整核验前不复制代码 |
| [AI-Novel-Writing-Assistant](https://github.com/ExplosiveCoderflome/AI-Novel-Writing-Assistant) | 默认 AGPL-3.0，另有商业许可 | 自动导演、卷战略、节奏板、章节执行、审核修复和状态回灌 | 只吸收产品思路，不复制实现 |
| [Vela](https://github.com/heider-x/vela) | GPL-3.0 | 本地优先、RAG、世界观和情节追踪 | 不复制 GPL 代码到当前工程 |

## 最终技术组合

1. **理解层**：模型多轮分析，采用章节、小故事、分卷、全书 Map-Reduce。
2. **记忆层**：SQL 结构化账本保存当前事实和时间版本，原文/摘要保留证据引用。
3. **检索层**：SQLite FTS5/BM25 + BGE-M3/Chroma + 关系图邻域，使用 RRF 融合。
4. **生成层**：LongWriter 式先规划后分段，章纲和场景卡约束每段，最后合并质检。
5. **工作流层**：持久化状态机、逐阶段检查点、幂等写入、恢复和人工接管。

不采用“只上一个向量库就解决长篇记忆”的方案。向量相似度无法独立保证人物当前状态、事实有效期、伏笔是否已经回收，也无法给百万字作品生成可靠的全局结构。
