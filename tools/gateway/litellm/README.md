# LiteLLM 本地模型网关

本机客户端统一使用 `http://127.0.0.1:4000/v1`。

| 模型 ID | 上游 | 使用场景 |
| --- | --- | --- |
| `local_asr` | 本机 oMLX 的 `Qwen3-ASR-1.7B-8bit` | OpenWhispr 听写、OpenClaw 语音消息、视频和音频转写 |
| `local_llm` | 本机 oMLX 的 `OMLX_TEXT_MODEL` | Easydict 翻译、Neovim 补全、短文本处理 |
| `bailian_ds` | 百炼 Token Plan 的 `deepseek-v4.1-flash-1017` | Qwen CLI、Claude Code、OpenClaw 对话 |

`local_asr` 走 `/v1/audio/transcriptions`，音频大小受 oMLX 的 100 MB 默认上限约束。`local_llm` 支持 `/v1/chat/completions` 和 `/v1/completions`，网关默认关闭思考。`bailian_ds` 支持 OpenAI Chat Completions 与 Anthropic Messages 兼容客户端。

## 启动与认证

从仓库根目录执行以下命令。变量示例见根目录 `.env.example`，服务启动时读取 `~/.env`。

```bash
./workbench service omlx status
./workbench install services
./workbench service litellm up
./workbench doctor services
```

修改仓库配置后先发布，再执行 `./workbench service litellm restart`。重启只重新创建网关容器，沿用现有 PostgreSQL。数据库位于 `$HOME/Documents/service-data/postgres`，可用 `AGENT_SERVICE_DATA_DIR` 指定其他数据根。`./workbench service litellm logs` 可查看网关日志。

每条模型路由配置独立的上游超时。`bailian_ds` 为 75 秒，`local_llm` 为 60 秒，`local_asr` 为 180 秒。文本路由的流式读取也使用相同限制，LiteLLM 层不在原路由自动重试。流式读取超时约束传输空闲，OpenClaw 另行判断是否有有效输出。

| 变量 | 用途 |
| --- | --- |
| `LITELLM_MASTER_KEY` | 本机管理、Dashboard 和密钥签发 |
| `LITELLM_LOCAL_API_KEY` | 本地应用的 Virtual Key，允许 `local_asr` 和 `local_llm` |
| `LITELLM_API_KEY_OPENAI` / `LITELLM_API_KEY_ANTHROPIC` | 调用 `bailian_ds` 的 Virtual Key |
| `OMLX_API_KEY` | LiteLLM 向 oMLX 认证 |
| `OMLX_BASE_OPENAI_POD` | Podman 内访问 oMLX，默认 `http://host.containers.internal:8037/v1` |
| `OMLX_TEXT_MODEL` | oMLX 注册的文本模型 ID，默认 `Qwen3.5-4B-MLX-4bit` |
| `BAILIAN_TOKEN_PLAN_API_KEY` | LiteLLM 向百炼 Token Plan 认证 |

在 Dashboard 的 Virtual Keys 页面按上表分配模型权限。M1 可在 oMLX 安装 0.8B，在 `~/.env` 设置 `OMLX_TEXT_MODEL=Qwen3.5-0.8B-MLX-4bit` 后重启 LiteLLM。客户端仍选择 `local_llm`。

## 本地应用接入

- OpenWhispr 的 Self-Hosted 听写基址填 `http://127.0.0.1:4000/v1`，模型填 `local_asr`。在 HTTP Headers 添加 `Authorization: Bearer <LITELLM_LOCAL_API_KEY>`。应用内润色配置见 [OpenWhispr 全局听写](../../../components/mac/docs/setup.md#openwhispr-全局听写)。
- 只使用语音模型的客户端可通过请求头 `X-Feipi-Dictation-Cleanup: on` 启用网关的文本规则，整理明显的口头填充词、重复起头和部分重复分句。响应头同名，`applied` 表示文本有改动，`unchanged` 表示保留原文。
- Easydict 的 OpenAI 服务把 API Endpoint 设为 `http://127.0.0.1:4000/v1/chat/completions`，模型列表和使用模型设为 `local_llm`，API Key 使用 `LITELLM_LOCAL_API_KEY`。
- Neovim 从交互 Shell 读取网关基址、`local_llm` 和本地虚拟密钥。新进程会读取新配置。
- 视频 Skill 和 OpenClaw 语音转写读取进程环境中的 `LITELLM_BASE_URL` 与 `LITELLM_LOCAL_API_KEY`。OpenClaw 的后台环境由原生网关安装入口刷新。

## 核对运行状态

```bash
curl --noproxy '*' -fsS http://127.0.0.1:4000/health/readiness
curl --noproxy '*' -fsS http://127.0.0.1:4000/v1/models -H "Authorization: Bearer $LITELLM_LOCAL_API_KEY"
./workbench service litellm status
```

401 时检查当前客户端密钥，403 时核对 Virtual Key 对模型的授权，404 时核对逻辑模型名和 oMLX 注册的上游 ID。`./workbench doctor services` 可核对挂载来源。Dashboard 登录问题可用 `tools/gateway/litellm/scripts/litellm.sh check-dashboard-auth` 检查本机鉴权记录。
