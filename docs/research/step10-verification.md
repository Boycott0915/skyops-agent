# Step 10 验证记录

> 日期：2026-12-03  
> 状态：**已完成**

## 交付物

| 模块 | 文件 | 技术点 |
|---|---|---|
| 图存储 | `src/skyops/knowledge/graph.py` | 图协议、内存 BFS、Neo4j 异步驱动、唯一约束、有限深度路径 |
| 向量存储 | `src/skyops/knowledge/vector.py` | 确定性 Hashing Embedding 基线、内存向量检索、真实 pgvector `<=>` 距离查询 |
| 融合 | `src/skyops/knowledge/fusion.py` | 按名次 RRF；图路径与向量分数不直接比较；透明 Lexical Reranker 基线 |
| GraphRAG | `src/skyops/knowledge/service.py`、`demo.py` | 设备—部件—缺陷—工单—规范图谱、来源列表、统一证据 |
| MCP | `knowledge.query` | GraphRAG 经真实 MCP 协议调用 |
| 评测 | `eval/graphrag_eval.py` | Vector-only / Graph-only / Fused 同条件 Recall@10 |

## 验证结果

```text
make lint: 通过（55 个源文件）
make test-all: 111 passed
  - 真实 Neo4j 5.26 多跳查询通过
  - 真实 pgvector pg17 相似度查询通过
  - MCP knowledge.query 通过
  - 其余测试保持通过
```

## GraphRAG 对照实测

合成多跳集合 `synthetic-demo-v1`，2 个问题、6 个预期证据：

| 模式 | Hits / Expected | Recall@10 |
|---|---:|---:|
| Vector-only | 3 / 6 | 0.50 |
| Graph-only | 6 / 6 | 1.00 |
| Fused | 5 / 6 | 0.8333 |

**结论不是“融合一定更好”**：在该多跳集合上图单独最好，融合反而稀释了一条证据。报告原样保留，未调参伪造提升。

## 本步修复的问题

- Neo4j 驱动与 SQLAlchemy engine 必须在创建它们的同一事件循环中关闭，已用 `try/finally` 修正。
- asyncpg 不会自动把 dict 编码为 JSONB，改为显式 JSON 字符串。
- Neo4j 属性使用 `SET n += $properties`，避免把嵌套 map 当成合法属性。
- 图遍历有最大深度且排除环路，避免无限路径。

## 边界

- Hashing Embedding 是离线确定性基线，不是语义模型；真实 Embedding 可通过同一接口替换。
- Lexical Reranker 是透明基线，不宣称 Cross-Encoder。
- 当前图谱与文档为合成数据，未使用旧项目或公司的真实资料。

## 结论

Step 10 验收完成，进入 Step 11：PostGIS 与约束航线工具。
