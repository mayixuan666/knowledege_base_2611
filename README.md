# 掌柜智库知识库 · 企业级 RAG 智能问答系统

面向产品手册 / 技术文档场景的企业级 **RAG（检索增强生成）知识库问答系统**，打通「文档导入 → 结构化解析 → 图文处理 → 智能切片 → 双向量入库 → 多路召回 → 融合重排 → 可溯源回答」全链路。

系统支持 PDF / Markdown 批量导入、图文混排文档解析、流式问答与多轮会话，通过检索增强 + 来源溯源约束大模型输出，解决知识分散、人工检索效率低与通用大模型幻觉等问题。

---

## ✨ 核心特性

- **双工作流编排**：基于 LangGraph 将导入 / 查询拆分为两条状态图（各 7 个节点），节点独立可测、可流式执行。
- **PDF 结构化解析**：接入 MinerU（VLM + OCR）将 PDF 转为 Markdown，支持轮询、超时控制与「直连优先 + 代理回退 + 指数退避 + ZIP 校验」下载策略。
- **图文增强**：调用 qwen3-vl 生成图片摘要并托管至 MinIO，替换文档本地图片引用，避免图文信息丢失。
- **智能切片**：按 Markdown 标题层级切分，长切短合、保留标题前缀，兼顾语义完整性与检索粒度。
- **主体识别**：LLM 从文件名 + 首段切片识别商品/设备主体，查询侧按相似度分档实现「命中 / 反问 / 兜底」。
- **混合检索**：BGE-M3 双向量（dense + sparse）+ Milvus 混合检索，支持元数据过滤。
- **三路召回 + 重排**：混合检索 / HyDE 假设性文档 / MCP 联网搜索，经 RRF 融合 + DashScope 重排 + 断崖截断。
- **流式交互**：FastAPI + SSE 推送进度与逐字输出，前端实时展示节点进度与图文答案。
- **多轮会话**：MongoDB 持久化会话历史，支持指代消解、历史恢复与清空。
- **工程化可靠**：后台任务异步执行长流程、幂等写入、内存任务表 + 轮询/SSE 双通道进度反馈。

---

## 🧱 技术栈

| 分类 | 技术 |
| --- | --- |
| 语言 / 框架 | Python、FastAPI、LangGraph、LangChain、Pydantic、Uvicorn |
| 向量检索 | Milvus（稠密 / 稀疏向量索引、混合检索 WeightedRanker） |
| Embedding | BGE-M3（dense + sparse 双向量） |
| LLM / 模型 | qwen-flash、qwen3-vl-flash、DashScope TextReRank |
| 文档解析 | MinerU（VLM + OCR） |
| 数据 / 存储 | MongoDB（会话历史）、MinIO（文件 / 图片对象存储） |
| 协议 / 工程 | SSE、MCP WebSearch、RESTful API、BackgroundTasks、python-dotenv、colorlog |
| 前端 | 原生 HTML / CSS / JavaScript、EventSource、轮询 |

---

## 🏗 架构总览

```
┌──────────────┐       ┌────────────────────────────────────────────┐
│  浏览器前端    │  HTTP/SSE  │          FastAPI 统一入口 (main.py)        │
│ index.html   │◄──────────►│  import_router + query_router           │
└──────────────┘            └──────────┬──────────────────┬──────────┘
                                       │                  │
                          ┌────────────▼─────────┐  ┌─────▼──────────────────┐
                          │  导入工作流 (LangGraph) │  │  查询工作流 (LangGraph)   │
                          │  PDF/MD → 向量入库      │  │  多路召回 → 融合重排 → 生成 │
                          └────────────┬─────────┘  └─────┬──────────────────┘
                                       │                  │
                 ┌───────────┬─────────┴────┬─────────────┼──────────┬──────────┐
                 │           │              │             │          │          │
              MinerU      qwen3-vl        BGE-M3        Milvus    DashScope    MCP
             (解析PDF)   (图片摘要)      (向量化)       (向量库)    (重排)    (联网搜索)
                 │           │              │             │
                 └───────────┴──────────────┴─────────────┤
                                                  MinIO / MongoDB
```

### 导入工作流（7 节点）

```
node_entry(任务分发)
   │
   ├─ .md ──────────────────────────┐
   └─ .pdf ─► node_pdf_to_md ───────┤
   (MinerU PDF→MD)                   ▼
                            node_md_img(图片摘要+MinIO托管)
                                     │
                            node_document_split(智能切片)
                                     │
                            node_item_name_recognition(主体识别)
                                     │
                            node_bge_embedding(BGE-M3 双向量)
                                     │
                            node_import_milvus(向量入库)
```

### 查询工作流（7 节点）

```
node_item_name_confirm(主体确认/改写/指代消解)
   │
   ├─ 命中 ─► 并行三路召回：
   │          ├─ node_search_embedding(混合检索)
   │          ├─ node_search_embedding_hyde(HyDE)
   │          └─ node_web_search_mcp(联网搜索)
   ├─ 歧义 ─► 反问澄清
   └─ 无结果 ─► 兜底提示
            │
      node_rrf(RRF 融合)
            │
      node_rerank(重排 + 断崖截断)
            │
      node_answer_output(答案生成 + SSE 输出)
```

---

## 📁 目录结构

```
knowledege_base_2611/
├── config/                          # 配置模块（dataclass + .env）
│   ├── mineru_config.py             # MinerU 解析配置
│   ├── embedding_config.py          # BGE-M3 配置
│   ├── lm_config.py                 # LLM / VLM 配置
│   ├── milvus_config.py             # Milvus 配置
│   ├── minio_config.py              # MinIO 配置
│   ├── reranker_config.py           # 重排模型配置
│   └── bailian_mcp_config.py        # MCP 联网搜索配置
│   # 注：MongoDB 连接在 utils/mongo_history_util.py 中直接读取
│   #     MONGO_URL / MONGO_DB_NAME，无独立 config 文件
├── processor/
│   ├── import_processor/            # 导入工作流
│   │   ├── main_graph.py            # 图编排 + 路由
│   │   ├── state.py                 # 状态类型定义
│   │   ├── base.py                  # 节点基类
│   │   └── nodes/                   # a~g 七个业务节点
│   └── query_processor/             # 查询工作流
│       ├── main_graph.py            # 图编排 + 路由
│       ├── state.py                 # 状态类型定义
│       ├── base.py                  # 节点基类
│       ├── nodes/                   # a~g 七个业务节点
│       └── prompt/                  # 提示词模板
├── utils/                           # 通用工具
│   ├── embedding_utils.py           # BGE-M3 单例 + 向量生成
│   ├── llm_utils.py                 # LLM 客户端缓存
│   ├── milvus_utils.py              # Milvus 混合检索封装
│   ├── minio_utils.py               # MinIO 客户端
│   ├── mongo_history_util.py        # 会话历史读写
│   ├── reranker_http_utils.py       # 重排调用
│   ├── sse_utils.py                 # SSE 队列 + 生成器
│   └── task_utils.py                # 内存任务追踪
├── web/
│   ├── api/
│   │   ├── main.py                  # 统一入口（合并导入 + 问答）
│   │   ├── import_service.py        # 导入路由
│   │   └── query_service.py         # 查询路由
│   └── page/
│       ├── index.html               # 统一前端（问答 + 导入 Tab）
│       ├── chat.html                # 问答页（可独立访问）
│       └── import.html              # 导入页（可独立访问）
├── doc/                             # 上传文件按日期分层存储
├── test/                            # 测试 / 调试脚本
├── tool/                            # 工具（logger 等）
├── .env.example                     # 环境变量模板
└── README.md
```

---

## 🚀 快速开始

### 1. 环境要求

- Python 3.10+
- 可用的 Milvus（默认 `localhost:19530`）
- MongoDB（默认 `localhost:27017`）
- MinIO（默认 `localhost:9000`）
- GPU 环境（可选，BGE-M3 向量化建议启用）

### 2. 安装依赖

```bash
pip install -r requirements.txt
```

> - BGE-M3 本地向量化依赖 `pymilvus.model` + `FlagEmbedding` + `torch` 等，`requirements.txt` 中已单独分组；若改用远端 Embedding 可忽略该组。
> - `torch` 需与本机 CUDA 版本匹配（示例为 CUDA 12.4），无 GPU 环境请改为 `pip install torch`。
> - 模型缓存路径由 `.env` 中 `MODELSCOPE_CACHE` / `HF_HOME` 指定，首次运行会自动下载 BGE-M3。

### 3. 配置环境变量

复制 `.env.example` 为 `.env`，按实际环境填写：

```bash
cp .env.example .env
```

关键配置项说明：

| 变量 | 说明 |
| --- | --- |
| `MINERU_API_TOKEN` / `MINERU_BASE_URL` | MinerU PDF 解析 API |
| `OPENAI_API_KEY` / `OPENAI_API_BASE` | LLM 兼容 API（阿里云 DashScope） |
| `LLM_DEFAULT_MODEL` / `VL_MODEL` / `ITEM_MODEL` | 通用 / 视觉 / 主体识别模型 |
| `BGE_M3_PATH` / `BGE_DEVICE` / `BGE_FP16` | BGE-M3 本地路径与运行设备 |
| `MILVUS_URL` / `CHUNKS_COLLECTION` / `ITEM_NAME_COLLECTION` | Milvus 连接与集合名 |
| `MONGO_URL` / `MONGO_DB_NAME` | MongoDB 连接与库名 |
| `MINIO_ENDPOINT` / `MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY` / `MINIO_BUCKET_NAME` | MinIO 对象存储 |
| `MCP_DASHSCOPE_BASE_URL` | MCP 联网搜索服务地址 |

### 4. 启动服务

```bash
python web/api/main.py
```

启动后访问：

- 统一前端入口：<http://127.0.0.1:8000/>
- 问答页面：<http://127.0.0.1:8000/chat.html>
- 导入页面：<http://127.0.0.1:8000/import.html>
- 接口文档（FastAPI 自动生成）：<http://127.0.0.1:8000/docs>

---

## 📡 API 接口

### 文件导入

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/upload` | 批量上传文件（PDF/MD），触发导入全流程，返回 `task_ids` |
| `GET` | `/status/{task_id}` | 查询单个任务处理进度与状态 |

### 智能问答

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/query` | 提交问题，支持流式 / 非流式 |
| `GET` | `/stream/{session_id}` | SSE 流式返回结果 |
| `GET` | `/history/{session_id}` | 查询会话历史 |
| `DELETE` | `/history/{session_id}` | 清空会话历史 |
| `GET` | `/health` | 健康检查 |

**请求示例（非流式）：**

```bash
curl -X POST http://127.0.0.1:8000/query \
  -H "Content-Type: application/json" \
  -d '{"query":"HAK180 烫金机怎么调温度？","session_id":"sess-001","is_stream":false}'
```

**请求示例（文件导入）：**

```bash
curl -X POST http://127.0.0.1:8000/upload \
  -F "files=@产品手册.pdf"
```

---

## 🔄 核心流程说明

### 文档导入

1. 前端上传 PDF/MD → 按「日期/TaskID」分层保存到本地。
2. 文件上传至 MinIO 持久化，随后由 `BackgroundTasks` 异步执行 LangGraph 导入工作流。
3. PDF 经 MinerU 转为 Markdown，图片由 qwen3-vl 生成摘要并托管至 MinIO。
4. Markdown 按标题层级智能切片（长切短合）。
5. LLM 识别商品/设备主体，BGE-M3 生成双向量，写入 Milvus。
6. 前端通过轮询 `/status/{task_id}` 实时展示节点进度。

### 智能问答

1. LLM 结合历史会话进行问题改写与指代消解，提取商品主体。
2. 在 Milvus 中检索确认主体，按相似度分档（≥0.8 命中 / 0.6–0.8 反问 / <0.6 兜底）。
3. 命中后并行执行三路召回：混合检索、HyDE、联网搜索。
4. 本地结果 RRF 融合，与联网结果合并后经重排模型精排 + 断崖截断。
5. LLM 基于参考内容 + 历史对话生成答案，SSE 流式推送，图片随答案一并展示。

---

## 🛠 工程可靠性设计

- **幂等写入**：Milvus 按 `file_title` / `item_name` 先删后插；MinIO 图片目录上传前清理旧文件。
- **异步解耦**：长流程由 `BackgroundTasks` 后台执行，不阻塞接口响应。
- **进度反馈**：内存任务表 + 轮询（导入）/ SSE（问答）双通道实时反馈节点进度。
- **异常兜底**：全流程异常捕获并更新任务状态为 `failed`；联网搜索、MinIO 上传失败均不中断主链路。
- **限流与重试**：视觉模型滑动窗口限流；下载环节指数退避重试。
- **配置外置**：所有敏感配置经 `.env` + dataclass 统一管理，代码无硬编码。

---

## 🧪 测试与调试

- 各节点均支持独立运行调试（`if __name__ == "__main__"`），可单独验证单个节点的输入输出。
- 导入工作流单测：`processor/import_processor/main_graph.py`
- 查询工作流单测：`processor/query_processor/main_graph.py`
- 前端调试脚本位于 `test/` 目录。

---

## 📝 说明

- 本系统当前任务状态存储于内存，适用于单进程部署；多进程 / 分布式场景需替换为 Redis 等外部存储。
- 默认运行于 `127.0.0.1:8000`，生产环境建议结合反向代理（Nginx）与进程管理（如 systemd / supervisor）部署。
