# Multi-Agent Demo —— 主-子 Agent 协作教学版

这是一个**纯手写**（不依赖 LangGraph / CrewAI 等框架）的多 Agent demo，演示
**一个主 Agent 管理三个子 Agent**。它是同仓库单 Agent 版本（`src/`）的进阶篇，
重点讲清楚多 Agent 系统最核心的三件事：

1. **通信**：主 Agent 如何把任务交给子 Agent、又如何拿回结果。
2. **工具**：不同 Agent 如何拥有各自不同的工具集。
3. **职责限制 / 权限**：如何用「最小权限」防止权限扩散与越权。

> 全部代码都写了详细中文注释，建议直接对照源码阅读。
> 想系统学习背后的原理，请配合阅读 [`knowledge.md`](./knowledge.md)（为入门者准备的详细知识手册）。

---

## 架构一览

```
            主 Agent (Supervisor)        ← 唯一工具：delegate（委派），自己不碰文件
                   │  delegate
       ┌───────────┼───────────┐
   探索员           阅读员          报告员
  (Explorer)      (Reader)      (Reporter)
   只读            只读           仅可写 output/
 list_files       read_file      write_report
 search_keyword
```

| Agent | 角色 | 工具白名单 | 读写权限 | 能否委派 |
|-------|------|-----------|---------|---------|
| 主 Agent | 规划 + 委派 + 汇总 | `delegate` | 不碰文件 | 可委派给 3 个子 Agent |
| 探索员 | 摸清结构、定位文件 | `list_files`, `search_keyword` | 只读 | 否 |
| 阅读员 | 读取文件、提炼要点 | `read_file` | 只读 | 否 |
| 报告员 | 产出 Markdown 报告 | `write_report` | 仅可写 `output/` | 否 |

---

## 快速运行（无需 API Key）

```bash
cd multi_agent_demo
pip install -r ../requirements.txt
python main.py
```

默认进入 **Mock 离线模式**：用脚本化方式模拟大模型的决策，但
**工具是真实执行的**（真的会列目录、读文件、写报告到 `output/report.md`）。
这样你不用花钱、不用联网，就能完整看到整个协作流程与日志。

### 切换到真实模型

在**上层仓库根目录**的 `.env` 里配置：

```env
DASHSCOPE_API_KEY=sk-你的真实APIKey
MODEL_NAME=qwen-max
# 可选：WORKSPACE_ROOT=要分析的项目目录（默认是本 demo 目录）
```

再次 `python main.py` 即自动切换为真实模型，并进入交互模式可自由提问。

---

## 三大学习要点详解

### 1. 通信（主-子 Agent 怎么对话）—— 见 `supervisor.py`

- 主 Agent 在自己的 ReAct 循环里调用 `delegate(agent_name, task)`。
- `delegate` 找到对应子 Agent，运行它的 `run(task)`，拿回**最终结论字符串**。
- 该结论作为一条 `tool` 消息（Observation）回到主 Agent 上下文，主 Agent 据此决定下一步。
- **子 Agent 之间不直接通信**：信息由主 Agent「把上一步结论写进下一个子任务描述」来传递。
- **上下文隔离**：每个 Agent 有独立的 `messages`，只有最终结论跨越边界，避免上下文污染与泄露。

### 2. 工具（每个 Agent 拿到的工具不同）—— 见 `tools.py` + `base_agent.py`

- 所有工具集中注册在 `TOOL_REGISTRY` / `TOOL_SCHEMAS`。
- 每个 Agent 启动时，`BaseAgent` 只会**按白名单**把它能用的工具装进来，
  并且**只把这些工具的 schema 告诉模型**（模型看不到自己没有的工具）。

### 3. 职责限制 / 权限（防止越权与权限扩散）—— 见 `permissions.py`

- **默认拒绝**：工具不在白名单一律拒绝（`check_tool_permission`）。
- **只读优先**：除报告员外都是只读。
- **写范围最小化**：报告员也只能写 `output/`（`write_report` 强制丢弃目录部分 + 路径安全检查）。
- **委派范围收窄**：只有主 Agent 能委派，且只能委派给白名单内子 Agent（`check_delegation`）。
- **委派深度限制**：`MAX_DELEGATION_DEPTH=1`，子 Agent 不能再往下委派，杜绝无限委派。
- **越权不崩溃**：权限被拒时不会让程序挂掉，而是把「权限错误」作为 Observation 反馈给模型，
  引导它改用合法策略（这也是健壮 Agent 的常见做法）。

---

## 文件导航

| 文件 | 作用 |
|------|------|
| `config.py` | 配置、Console、全局安全边界、Mock/真实模式切换 |
| `permissions.py` | **权限/职责限制模型（重点）** |
| `tools.py` | 底层工具实现 + 路径安全 + 工具 Schema |
| `llm.py` | 真实 Qwen 客户端 + Mock 离线客户端 |
| `prompts.py` | 各 Agent 的系统提示词（岗位说明书） |
| `base_agent.py` | **通用 ReAct 循环 + 权限网关（重点）** |
| `sub_agents.py` | **三个子 Agent 的权限差异（重点）** |
| `supervisor.py` | **主 Agent + delegate 委派通信（重点）** |
| `main.py` | 入口：欢迎界面 + 运行流程 |

---

## 可以怎么继续扩展

- **并行委派**：把顺序委派改成并发（如 `concurrent.futures`），演示子 Agent 并行提效。
- **能力令牌（JWT）**：把 `AgentPermission` 换成带签名、带 TTL 的令牌，做更真实的零信任。
- **共享记忆 / 黑板**：加一个受控的共享状态，替代「经由主 Agent 传话」。
- **审计链**：给每次委派/工具调用打 trace_id，输出完整有向图日志。
- **升级框架**：跑通手写版后，再用 LangGraph / OpenAI Agents SDK 重构，对比框架帮你做了什么。
