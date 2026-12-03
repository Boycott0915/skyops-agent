# 可观测部署

## OpenTelemetry + Jaeger

```bash
make observe-up
export OTEL_ENABLED=true
export OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318
```

- 应用通过 OTLP HTTP 向 Collector 发送 Trace。
- Collector 转发至 Jaeger，界面为 `http://localhost:16686`。
- API、Worker、MCP Client/Server 使用 W3C `traceparent` 串联。

该 profile 是可选本地联调环境；未启动时不影响单元测试。

## Langfuse

设置真实环境变量后启用：

```bash
export LANGFUSE_ENABLED=true
export LANGFUSE_HOST=http://localhost:3000
export LANGFUSE_PUBLIC_KEY='...'
export LANGFUSE_SECRET_KEY='...'
```

`LangfuseModelObserver` 使用 Langfuse 3.x 的 `start_generation()`，记录模型、Prompt 版本、Token、成本、延迟和摘要。默认只记录输入/输出 digest，不记录原始敏感文本。

Langfuse 服务本身未随项目默认启动；测试通过 fake client 验证适配器，不把该测试写成 Langfuse 生产部署验收。
