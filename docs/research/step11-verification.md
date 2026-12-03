# Step 11 验证记录

> 日期：2026-12-03  
> 状态：**已完成**

本步只作为确定性工具样例，不继续扩展飞行业务。

## 实现与实测

- `src/skyops/route/geo.py`：PostGIS SRID 0 本地平面 Polygon、`ST_Intersects`、GiST 索引。
- `src/skyops/route/planner.py`：A* 有界网格绕行、OR-Tools 访问顺序、实际绕行航段 `legs`。
- `src/skyops/route/service.py`：使用最新禁飞区直接校验现有航段，不用“可重新规划”冒充旧航线有效。
- `tests/integration/test_postgis.py`：真实 `postgis/postgis:17-3.5` 容器通过。
- `tests/unit/test_route.py`：绕行、目标不可达、顺序优化、动态禁飞、距离预算等 6 项通过。
- `eval/route_eval.py` / `docs/reports/route-eval.json`：最近邻与 OR-Tools 同输入对照。

## 对照结果

两个合成用例中优化结果与最近邻距离相同，`optimized_not_worse=true`。**没有虚构优化率，也不把工具样例当作飞行性能指标。**

## 总体验证

```text
make lint：通过（64 个源文件）
make test-all：126 passed
真实 MCP smoke：12 tools，initialize/list/call 成功，进程干净停止
```

Step 11 验收完成，进入项目定稿；不再扩展业务数值或真实飞行能力。
