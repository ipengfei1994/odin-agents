# 08｜本机部署（Ollama + Python）

**对应方案**：plan.md §8；代码 `pilot/aitown/llm.py`（`OllamaClient`）
**用途**：部署过程中遇到问题时，把报错和环境信息一起交给助手排查；或者让助手根据你的系统生成一步一步的安装清单。

---

## Prompt A：生成本机安装清单

```text
我要在自己的笔记本上部署一个本地 LLM 仿真实验环境，请给出一步一步、可以逐条复制执行的安装清单，并在每一步之后给出“如何确认这一步成功”。

我的环境：
- 系统：${Windows 11 / Ubuntu 22.04 / WSL2}
- CPU：AMD Ryzen 9 7945HX；GPU：RTX 4060 Laptop 8GB；内存 32GB
- 已安装：${已安装的软件，例如 Python 3.12、Git、NVIDIA 驱动版本}

需要完成：
1. 安装 Ollama，确认它使用 GPU（ollama ps 中 PROCESSOR 为 100% GPU）。
2. 配置环境变量：OLLAMA_NUM_PARALLEL=2、OLLAMA_FLASH_ATTENTION=1、OLLAMA_KEEP_ALIVE=30m（说明在我的系统里如何设置、如何让它生效）。
3. 拉取模型 qwen3:4b-instruct-2507-q4_K_M 和 qwen2.5:3b-instruct-q4_K_M（如果标签名可能有变化，告诉我去哪里核对）。
4. 用 curl 或 PowerShell 的 Invoke-RestMethod 调用 http://localhost:11434/api/chat，传入 format 为一个 JSON Schema，确认能返回符合 schema 的 JSON。给出完整的请求示例。
5. 在 pilot 目录创建 Python 虚拟环境，安装 requirements.txt，运行 python -m pytest -q tests。
6. 运行 python scripts/bench_llm.py --reps 2 --same-seed-reps 1 --set llm.backend=ollama，确认能连上模型。

请不要假设我有管理员以外的特殊权限；涉及显存的建议请基于 8GB 显存。
```

## Prompt B：排查部署问题

```text
我在部署 / 运行 AI 小镇试点时遇到问题，请帮我排查。

【现象】${例如：bench_llm.py 全部 valid=False；或 ollama ps 显示 40% CPU；或 requests 超时}
【命令】${完整命令}
【报错 / 输出】${完整粘贴，含 Traceback}
【环境】Ollama 版本：${ollama -v}；模型：${ollama list}；显卡：${nvidia-smi 输出}；Python：${python -V}
【相关配置】configs/base.yaml 中 llm 段：${粘贴}
【一条失败调用的记录】llm_calls.jsonl 中的一行：${粘贴，可删去 messages 字段}

请：
1. 列出最可能的 3 个原因，按可能性排序，并说明依据；
2. 每个原因给出一条用来确认的命令；
3. 给出修复步骤；如果需要改代码（例如 llm.py 中 OllamaClient 的请求参数），给出最小补丁；
4. 修复后用哪条命令验证。
```

---

## 附：`OllamaClient` 实际发送的请求（便于核对）

```json
{
  "model": "qwen3:4b-instruct-2507-q4_K_M",
  "messages": [{"role": "system", "content": "..."}, {"role": "user", "content": "..."}],
  "stream": false,
  "format": { "type": "object", "properties": { "...": "..." }, "required": ["..."] },
  "keep_alive": "30m",
  "options": {"temperature": 0.7, "top_p": 0.9, "num_ctx": 4096, "num_predict": 400, "seed": 123456}
}
```

配置中若写了 `llm.think: false`，请求中会额外带 `"think": false`（用于关闭 Qwen3-8B 等混合思考模型的思考输出）；
Qwen3-4B-Instruct-2507 本身不输出思考内容，不需要这个键。程序也会在解析前去掉 `<think>...</think>`。
