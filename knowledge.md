# Multi-Agent Demo 知识手册（入门者向）

> 这份文档是配合本仓库代码的「学习教材」。
> 目标：让一个**几乎没写过 Agent**的人，通过这个 demo 把多 Agent 系统的核心原理吃透，
> 为后续做实战项目打基础。
>
> 阅读建议：先把 [`README.md`](./README.md) 跑一遍看到效果，再回到这里逐节学习，
> 每学一节就去对应的源码文件里对照着看（每个文件都有详细中文注释）。

---

## 目录

1. [先建立整体认知](#1-先建立整体认知)
2. [基础概念：LLM、Agent、Tool Calling](#2-基础概念llmagenttool-calling)
3. [ReAct 循环：Agent 的「思考-行动」引擎](#3-react-循环agent-的思考-行动引擎)
4. [为什么要用多 Agent？](#4-为什么要用多-agent)
5. [多 Agent 架构模式](#5-多-agent-架构模式)
6. [核心一：主-子 Agent 通信](#6-核心一主-子-agent-通信)
7. [核心二：工具（Function Calling）](#7-核心二工具function-calling)
8. [核心三：职责限制与权限安全](#8-核心三职责限制与权限安全)
9. [上下文管理与 Token 控制](#9-上下文管理与-token-控制)
10. [错误处理与健壮性](#10-错误处理与健壮性)
11. [逐文件源码导读](#11-逐文件源码导读)
12. [动手练习（从易到难）](#12-动手练习从易到难)
13. [从手写到框架](#13-从手写到框架)
14. [通往实战项目的路线图](#14-通往实战项目的路线图)
15. [术语表](#15-术语表)
16. [常见问题 FAQ](#16-常见问题-faq)

---

## 1. 先建立整体认知

本 demo 实现了「**一个主 Agent 管理三个子 Agent**」的系统：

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

它要演示的三件事，也是任何多 Agent 系统都绕不开的三件事：

| 主题 | 一句话 | 对应源码 |
|------|--------|---------|
| **通信** | 主 Agent 怎么把活派下去、又怎么拿回结果 | `supervisor.py` |
| **工具** | 每个 Agent 各自能用哪些「手脚」 | `tools.py` + `base_agent.py` |
| **职责限制** | 怎么用最小权限防止越权和失控 | `permissions.py` |

如果你只记一句话：**多 Agent = 把一个大任务拆给多个「各有专长、各有权限边界」的小 Agent，由一个协调者编排它们协作。**

---

## 2. 基础概念：LLM、Agent、Tool Calling

### 2.1 LLM（大语言模型）

LLM（如 Qwen、GPT、Claude）本质是一个「**根据上文预测下文**」的函数：你给它一段文本（messages），它返回一段文本。

它本身**不能**联网、不能读你的文件、不能执行代码——它只会「说话」。

### 2.2 从 LLM 到 Agent

那 LLM 怎么帮我们「干活」？答案是给它**工具**，并让它在一个**循环**里反复决策。

> **Agent ≈ LLM + 工具 + 循环 + 记忆（上下文）**

- **LLM**：负责「思考、决策」（要不要用工具？用哪个？参数是什么？）
- **工具（Tools）**：负责「真正执行」（读文件、查数据库、调 API……）
- **循环**：让模型「思考→执行→看结果→再思考」，直到任务完成
- **记忆/上下文**：把每一步的对话和工具结果累积起来，模型才能「记住」前面发生了什么

本 demo 里，`base_agent.py` 的 `run()` 就是这个循环；`tools.py` 是工具；`messages` 列表就是记忆。

### 2.3 Tool Calling（工具调用 / Function Calling）

这是现代 LLM 的关键能力：你把「有哪些工具、每个工具要什么参数」用 **JSON Schema** 告诉模型，模型在需要时不会直接回答，而是返回一个「**我要调用工具 X，参数是 Y**」的结构化请求。

流程是这样的：

```
你 → 把 messages + 工具说明书(tools) 发给模型
模型 → 返回 tool_calls：{name: "read_file", arguments: {"path": "a.py"}}
你的代码 → 真正执行 read_file("a.py")，拿到结果
你 → 把结果作为一条 "tool" 消息再发给模型
模型 → 基于结果继续思考……
```

**关键点**：工具调用是「模型说要调用，你的代码去执行」。模型永远不会自己执行任何东西——这给了我们一个天然的「拦截点」去做权限控制（见第 8 节）。

对应代码：`tools.py` 里的 `TOOL_SCHEMAS` 就是给模型看的「说明书」，`TOOL_REGISTRY` 是「说明书 → 真实函数」的映射。

---

## 3. ReAct 循环：Agent 的「思考-行动」引擎

**ReAct = Reasoning（推理）+ Acting（行动）**，是最经典、最容易手写的 Agent 模式。

一次完整的循环：

```
用户任务
  │
  ▼
┌─────────────────────────────────────────┐
│ (Reason) 模型思考：这一步要做什么？        │
│   - 需要更多信息 → 决定调用某个工具         │
│   - 信息够了    → 直接给出最终答案          │
└─────────────────────────────────────────┘
  │ 调用工具
  ▼
┌─────────────────────────────────────────┐
│ (Act) 你的代码执行工具                     │
└─────────────────────────────────────────┘
  │ 工具结果
  ▼
┌─────────────────────────────────────────┐
│ (Observation) 把结果塞回 messages          │
└─────────────────────────────────────────┘
  │
  └──────────► 回到 Reason，直到模型不再调用工具
```

对应 `base_agent.py` 的核心逻辑（简化版）：

```python
messages = [system_prompt, user_task]
while step < MAX_STEPS:          # 上限保护，防止死循环
    resp = client.chat(messages, tools)   # Reason
    messages.append(resp.raw_message)
    if not resp.tool_calls:               # 没有工具调用 = 给出最终答案
        return resp.content
    for tc in resp.tool_calls:            # Act
        result = run_tool(tc)
        messages.append(tool_message(result))  # Observation
```

**入门者最该理解的 3 个点**：

1. **「模型不调用工具」就是结束信号**：模型认为信息够了，就直接说话，循环停止。
2. **必须有步数上限 `MAX_STEPS`**：否则模型可能反复调用工具陷入死循环，烧光你的 token / 钱。
3. **Observation 一定要塞回 messages**：否则模型「看不到」工具结果，等于白干。

---

## 4. 为什么要用多 Agent？

单个 Agent 也能用工具、能循环，为什么还要拆成多个？

### 4.1 单 Agent 的痛点

- **上下文爆炸**：一个 Agent 干所有事，messages 越堆越长，超出上下文窗口，且 token 成本飙升。
- **注意力分散**：又要探索、又要读码、又要写报告，系统提示词臃肿，模型容易「跑偏」。
- **权限粗放**：一个 Agent 拥有所有工具（读+写+删），一旦出错或被攻击，破坏面很大。

### 4.2 多 Agent 的好处

- **关注点分离**：每个子 Agent 只干一件事，提示词简单、行为可控、更可靠。
- **上下文隔离**：每个子 Agent 有自己独立的对话历史，互不污染（见 6.3）。
- **权限最小化**：每个子 Agent 只拿它需要的工具/权限，安全边界清晰（见第 8 节）。
- **可并行**：互不依赖的子任务可以并行跑，提速（本 demo 为教学用顺序执行，扩展见 12 节）。
- **可复用/可替换**：子 Agent 像「积木」，可以单独测试、替换、升级。

### 4.3 但不要为了多而多

简单任务用「单 Agent + 几个工具」就够了。**只有当任务足够复杂、职责能清晰拆分时**，多 Agent 才划算——否则 Agent 之间的通信开销和复杂度反而拖累你。

---

## 5. 多 Agent 架构模式

常见的几种拓扑（本 demo 用的是第一种）：

### 5.1 Supervisor / 协调者模式（本 demo）

一个主 Agent 居中调度，子 Agent 互不直接对话，全部通过主 Agent 协调。

```
        Supervisor
       /    |     \
   子A    子B     子C
```

- 优点：**控制集中、易审计、易加权限**。新手首选。
- 缺点：主 Agent 是瓶颈，所有信息要经它中转。

### 5.2 流水线 / Pipeline 模式

子 Agent 像工序一样串起来：A 的输出是 B 的输入。

```
子A → 子B → 子C
```

- 适合「步骤固定」的任务（如 抽取 → 清洗 → 汇总）。

### 5.3 群体 / Swarm（去中心化）模式

Agent 之间可以互相「转交（handoff）」控制权，没有唯一中心。

- 灵活但**难控制、难审计**，新手不建议一上来就用。

> 本手册聚焦 **Supervisor 模式**，因为它最能清楚地体现「通信 / 工具 / 职责限制」三件事。

---

## 6. 核心一：主-子 Agent 通信

这是初学者最容易困惑的地方：「Agent 之间到底是怎么说话的？」

### 6.1 关键思想：把「子 Agent」当成「一个工具/函数」

在本 demo 里，**子 Agent 对主 Agent 来说就是一个特殊的工具**，名字叫 `delegate`。

主 Agent 在自己的 ReAct 循环里「决定调用 delegate」，就像调用 `read_file` 一样自然：

```python
# 主 Agent 的一次决策（模型生成）
delegate(agent_name="explorer", task="列出项目结构并找出关键文件")
```

`delegate` 工具内部会：

1. 找到名为 `explorer` 的子 Agent；
2. 调用它的 `run(task)` —— 子 Agent 跑它**自己的**一整个 ReAct 循环；
3. 拿到子 Agent 的**最终结论字符串**；
4. 把这个结论作为一条 `tool`（Observation）消息，返回主 Agent 的上下文。

对应源码：`supervisor.py` 的 `_delegate()` 方法。这种「**Agent-as-a-Tool**」是业界最常见的实现方式之一（另一个常见词叫 **handoff**）。

### 6.2 一次完整的委派时序

```
主Agent: (思考) 我需要先摸清结构 → 调用 delegate(explorer, "列结构")
   │
   ├─► 探索员.run("列结构")
   │       ├─ (Reason) 我该用 list_files
   │       ├─ (Act) list_files(".")  → 真实列出目录
   │       ├─ (Observation) 目录树...
   │       └─ (Reason) 信息够了 → 返回结论"项目有 config.py / tools.py ..."
   │
   ◄── 结论作为 Observation 回到主Agent上下文
主Agent: (思考) 有了结构 → 调用 delegate(reader, "阅读这些文件: config.py ...")
   │   （注意：主Agent把上一步结论写进了下一个任务！见 6.4）
   ...
主Agent: (思考) 三步都做完了 → 不再调用工具，直接给用户最终总结
```

你在运行 demo 时看到的 `📨 委派 主Agent ──▶ 探索员` 这行日志，就是这一刻。

### 6.3 上下文隔离（非常重要的设计）

每个 Agent 在 `run()` 里都**新建了自己的 `messages`**：

```python
messages = [
    {"role": "system", "content": self.system_prompt},
    {"role": "user", "content": task},
]
```

这意味着：

- 子 Agent **看不到**主 Agent 的完整对话，也看不到别的子 Agent 的内部过程。
- 只有「最终结论」这一个字符串会跨越边界传回去。

**为什么这样设计？**

- **省 token / 防爆炸**：子 Agent 的中间步骤（可能很长）不会污染主 Agent 上下文。
- **更安全**：子 Agent 的内部数据不会无意泄露给上级或同级。
- **更聚焦**：每个 Agent 只看到与自己任务相关的信息，决策更准。

> 这是多 Agent 相比「一个超长对话」的核心优势之一：**信息按需流动，而不是全员共享一切。**

### 6.4 子 Agent 之间怎么传信息？

注意：本 demo 里**子 Agent 之间不直接通信**。探索员的结论要给阅读员用，是靠**主 Agent 把上一步结论写进下一个子任务的描述里**：

```
主Agent 收到 explorer 的结论："关键文件有 config.py, tools.py..."
   ↓ 主Agent 组织下一个任务
delegate(reader, "请阅读这些关键文件并提炼职责：config.py, tools.py...")
```

这种「**经由协调者中转**」的方式简单、可控、好审计。更高级的做法是用「**共享黑板 / 共享记忆**」（一个受控的共享状态区），但那会增加复杂度和新的安全问题，建议入门阶段先掌握中转模式。

### 6.5 通信里的「消息角色」小知识

OpenAI 兼容接口的 `messages` 里每条消息有个 `role`：

- `system`：系统提示词（岗位说明书），定义 Agent 身份与规则。
- `user`：用户/上级交给它的任务。
- `assistant`：模型自己说的话（可能含 `tool_calls`）。
- `tool`：工具执行结果（Observation），必须带 `tool_call_id` 与之前的调用对应上。

理解这四个角色，你就理解了「一段 Agent 对话」的全部结构。

---

## 7. 核心二：工具（Function Calling）

### 7.1 工具 = Agent 的手和脚

模型只会「说」，工具让它能「做」。本 demo 有 4 个工具：

| 工具 | 作用 | 读/写 |
|------|------|-------|
| `list_files` | 列目录结构 | 读 |
| `read_file` | 读文件内容（带行号） | 读 |
| `search_keyword` | 搜索关键词 | 读 |
| `write_report` | 写报告到 `output/` | 写 |

### 7.2 工具的「说明书」：JSON Schema

模型靠 Schema 来理解工具。Schema 写得好不好，直接决定模型用得对不对：

```python
{
  "type": "function",
  "function": {
    "name": "read_file",
    "description": "读取文件内容（带行号）。大文件建议先用 search_keyword 定位。",
    "parameters": {
      "type": "object",
      "properties": {
        "path": {"type": "string", "description": "文件路径"},
        "max_lines": {"type": "integer", "description": "最多读几行，默认120"}
      },
      "required": ["path"]
    }
  }
}
```

**写 Schema 的经验**：

- `description` 要写清楚**用途**和**注意事项**（比如「大文件先 search 再 read」），相当于在「教」模型怎么用。
- 参数尽量加 `description`，必要时用 `enum` 限定取值（本 demo 的 `delegate` 就用 enum 限定了只能委派给三个子 Agent）。
- `required` 标明必填参数，减少模型漏传。

### 7.3 工具注册表 + 按白名单分发

本 demo 把工具集中注册在 `tools.py`：

```python
TOOL_REGISTRY = {"list_files": list_files, "read_file": read_file, ...}  # 名字→函数
TOOL_SCHEMAS  = {"list_files": {...}, "read_file": {...}, ...}            # 名字→说明书
```

然后每个 Agent 启动时，`base_agent.py` 只挑出它白名单里的工具：

```python
self.tool_functions = {n: f for n, f in TOOL_REGISTRY.items()
                       if n in permission.allowed_tools}
self.schemas = get_schemas_for(permission.allowed_tools)  # 只把允许的工具告诉模型
```

**这点很关键**：模型连「自己没有的工具长什么样」都不知道（schema 里根本没有），从源头降低乱调用的概率。这就把「工具」和「职责限制」自然地连了起来。

### 7.4 工具返回 = 下一轮的 Observation

工具执行完，结果会被包成 `tool` 消息塞回 messages。所以工具返回**应该是对模型友好的文本/结构化字符串**，让它好理解。本 demo 的工具都返回清晰的字符串（带行号、带文件:行号:内容等）。

---

## 8. 核心三：职责限制与权限安全

> 这是多 Agent 系统里**最被低估、也最重要**的一环。建议反复读 `permissions.py`。

### 8.1 为什么权限如此重要：权限扩散

想象一下：你有一个能「读+写+删任意文件」的子 Agent。如果它被一段恶意文件内容里的指令带偏（这叫 **Prompt Injection / 提示注入**），或者自己幻觉出错，它就能删掉你的代码、泄露你的密钥。

在多 Agent 系统里，风险会**沿着委派链级联放大**：一个被攻破的 Agent 可能继续委派、调用更多工具……这叫 **权限扩散（privilege escalation / scope creep）**。

**结论：部署多 Agent 之前，必须先把权限边界设计好。**

### 8.2 本 demo 的权限模型（`permissions.py`）

用一个数据类 `AgentPermission` 给每个 Agent 发一张「能力凭证」：

```python
@dataclass
class AgentPermission:
    name: str                  # 谁
    allowed_tools: Set[str]    # 能用哪些工具（白名单）
    read_only: bool            # 是否只读
    write_scope: str           # 唯一能写的目录
    can_delegate_to: Set[str]  # 能把任务委派给谁
```

三个子 Agent 的权限差异一目了然（见 `sub_agents.py`）：

| Agent | allowed_tools | read_only | write_scope | can_delegate_to |
|-------|---------------|-----------|-------------|-----------------|
| 探索员 | `list_files, search_keyword` | ✅ | 无 | 无 |
| 阅读员 | `read_file` | ✅ | 无 | 无 |
| 报告员 | `write_report` | ❌ | 仅 `output/` | 无 |
| 主Agent | `delegate` | ✅ | 无 | 三个子 Agent |

### 8.3 六条安全原则（都在代码里落地了）

1. **默认拒绝（Default-Deny）+ 白名单**
   工具不在 `allowed_tools` 里一律拒绝。由 `check_tool_permission()` 这个「网关」统一执行——**所有工具调用都必须先过它**（集中、不可绕过）。

2. **最小权限（Least Privilege）**
   每个 Agent 只拿「完成本职工作所需的最少工具」，不多给。

3. **只读优先**
   除非明确需要写，否则一律 `read_only=True`。本 demo 4 个 Agent 里只有报告员可写。

4. **写范围最小化**
   即使可写，也只能写指定目录。`write_report` 强制把文件丢进 `output/`（用 `os.path.basename` 削掉任何目录部分），再叠加一次路径安全检查。**双保险**。

5. **委派范围收窄 + 深度限制**
   只有主 Agent 能委派（`can_delegate_to` 非空），且只能委派给白名单内的子 Agent（`check_delegation()` 网关）。委派深度由 `MAX_DELEGATION_DEPTH=1` 限制——子 Agent 不能再往下委派，**杜绝无限委派**。

6. **越权不崩溃，而是「教育」模型**
   权限被拒时不让程序挂掉，而是把「权限错误」作为一条 Observation 反馈给模型，引导它换个合法策略。这让 Agent 更健壮。

### 8.4 物理边界 vs 逻辑边界

本 demo 有两层防线，缺一不可：

- **物理边界（路径安全）**：`tools.py` 的 `_is_path_safe()` 用 `os.path.realpath` 把路径解析成真实绝对路径，确保它在 `WORKSPACE_ROOT` 之内，防止 `../../etc/passwd` 这种**逃逸**。
- **逻辑边界（权限白名单）**：`permissions.py` 控制「谁能用哪个工具」。

> 记忆口诀：**路径安全管「能碰多大范围」，权限白名单管「谁能动手」。**

### 8.5 延伸：业界更严格的做法（了解即可）

真实的企业级系统会更进一步（这里只需建立印象，实战时再深入）：

- **能力令牌（Capability Token，常用 JWT）**：把权限做成带签名、带过期时间（TTL）的令牌，每次调用工具都要出示、由网关校验。
- **单调收窄（Monotonic Narrowing）**：委派只能「缩小」权限，子 Agent 权限必须是父 Agent 的子集，绝不能放大。
- **零信任（Zero Trust）**：不因为「是我的子 Agent」就默认信任，每一步都校验。
- **审计链（Audit Log）**：给每次委派/工具调用打 trace_id，记录完整有向图，事后可追溯。
- **微分段**：按功能把 Agent 分组（研究组/管理组/财务组），跨组通信需显式授权。

本 demo 用最朴素的代码体现了前几条的「精神内核」，等你理解了，再上框架/令牌就水到渠成。

---

## 9. 上下文管理与 Token 控制

LLM 有「上下文窗口」上限，且 token 越多越贵越慢。多 Agent 的一大价值就是帮你管理上下文。

入门阶段要知道的几招（本 demo 都有体现）：

1. **上下文隔离**（第 6.3 节）：子 Agent 独立 messages，只回传结论。
2. **分段读取**：`read_file` 限制 `max_lines`，大文件不一次读完。
3. **先搜后读**：`search_keyword` 先定位，再用 `read_file` 精读关键片段，避免读一堆无关内容。
4. **步数上限**：`MAX_STEPS` 防止无限循环堆积上下文。
5. **截断展示**：日志里工具返回只展示前 300 字符（仅影响显示，不影响喂给模型的内容）。

进阶（实战会用到，本 demo 未实现）：
- 用 `tiktoken` 之类计数 token，超阈值就**摘要旧历史**或**滑动窗口**丢弃最早消息。
- 把长期信息放进外部「记忆库」（如向量数据库 / mem0），按需检索（RAG）。

---

## 10. 错误处理与健壮性

一个能用的 Agent，30% 是主逻辑，70% 是处理各种意外。本 demo 体现的几点：

- **工具内部 try/except**：读文件失败、路径不存在，都返回**字符串错误信息**而不是抛异常崩溃。
- **错误即 Observation**：把错误回传给模型，让它「看到」并调整（比如换个路径）。
- **权限拒绝同理**：见 8.3 第 6 条。
- **参数解析容错**：模型给的工具参数 JSON 可能不合法，`llm.py` 里 `json.loads` 包了 try/except。
- **步数/深度上限**：防止失控。

实战还会加：超时重试（指数退避）、幂等性、危险操作需人工确认（Human-in-the-loop）等。

---

## 11. 逐文件源码导读

建议按这个顺序读，每个文件配合本手册对应章节：

| 顺序 | 文件 | 读它学什么 | 对应章节 |
|------|------|-----------|---------|
| 1 | `config.py` | 配置、全局安全边界、Mock/真实切换 | 2, 8.4 |
| 2 | `permissions.py` | **权限模型 + 两个网关函数（重点）** | 8 |
| 3 | `tools.py` | 工具实现、路径安全、Schema | 7, 8.4 |
| 4 | `llm.py` | LLM 抽象层、真实 vs Mock | 2.3 |
| 5 | `prompts.py` | 每个 Agent 的「岗位说明书」 | 6.5 |
| 6 | `base_agent.py` | **ReAct 循环 + 权限网关（重点）** | 3, 7.3 |
| 7 | `sub_agents.py` | **三个子 Agent 的权限差异（重点）** | 8.2 |
| 8 | `supervisor.py` | **主 Agent + delegate 委派（重点）** | 6 |
| 9 | `main.py` | 把一切串起来的入口 | 1 |

**特别提示：Mock 模式怎么工作的？**

`llm.py` 里有两个客户端：`RealLLMClient`（调真实 Qwen）和 `MockLLMClient`（离线脚本）。没配 API Key 时自动用 Mock。Mock 会根据「当前 Agent 角色」和「已执行工具次数」按剧本返回下一步动作——**但工具是真实执行的**（真会列目录/读文件/写报告）。这样你零成本就能看到完整协作流程。配上真实 Key 后，业务代码一行不用改就切换成真模型。这种「面向接口编程、屏蔽底层差异」的思路，本身就是很值得学的工程能力。

---

## 12. 动手练习（从易到难）

学完别只看，动手改才记得牢。建议依次尝试：

**入门级**
1. 跑通 Mock 模式，对着日志把「委派 → 子 Agent 工具调用 → 返回结论」的流程讲给自己听一遍。
2. 修改 `prompts.py` 里某个子 Agent 的提示词，观察行为变化。
3. 给探索员**临时**加上 `read_file` 工具（改 `sub_agents.py` 的 `allowed_tools`），看它行为怎么变。

**进阶级**
4. **故意制造越权**：让某个子 Agent 去调用它没有的工具，观察 `permissions.py` 的网关如何拦截并回传错误（在真实模型模式下最明显）。
5. 新增一个工具，比如 `count_lines(path)`（统计文件行数），完成「实现函数 → 注册 → 写 Schema → 加进某 Agent 白名单」全流程。
6. 新增第四个子 Agent，比如「评审员（Critic）」，在报告写完后检查报告质量。

**挑战级**
7. 把顺序委派改成**并行**：用 `concurrent.futures.ThreadPoolExecutor` 让探索和某些独立子任务并行跑。
8. 实现一个**简单的审计日志**：把每次委派/工具调用追加到一个列表，最后打印整条「委派链」。
9. 给 `AgentPermission` 加上 `ttl`（有效期）和简单签名，模拟「能力令牌」。

---

## 13. 从手写到框架

**为什么先手写？** 因为框架会把「循环、状态、工具调用、权限」都封装掉。你先手写一遍，才能真正看懂框架在替你做什么。

跑通本 demo 后，推荐去了解这些主流框架（用它们重写一遍本 demo 是极好的练习）：

- **LangGraph**：把 Agent 流程建模成「状态图（StateGraph）」，原生支持循环、并行分支、checkpoint（断点/时间旅行调试）、状态持久化。2026 年的生产级常用选择。
- **OpenAI Agents SDK**：轻量，内置 `Runner.run`、handoff（Agent 间转交）、sandbox 等，代码简洁。
- **CrewAI**：以「角色 + 任务 + 协作」为核心，快速搭多 Agent「团队」。
- **Microsoft Agent Framework**：偏企业级，跨语言、支持持久化工作流。

用框架重写时你会发现，它们帮你解决了：状态序列化、重试回退、工具并行、人类介入（HITL）等——而这些概念你在手写版里已经见过雏形了。

---

## 14. 通往实战项目的路线图

给你一条循序渐进的学习路径：

1. **吃透本 demo**：能独立讲清「通信 / 工具 / 职责限制」三件事，并完成第 12 节练习。
2. **单 Agent 实战**：做一个带 3-5 个工具的实用单 Agent（如「本地文件助手」「API 查询助手」），重点练 Tool Calling、上下文管理、错误处理。
3. **多 Agent 实战**：用 Supervisor 模式做一个「研究团队」：协调者 → 检索 → 阅读/整理 → 撰写 → 评审。引入记忆和并行。
4. **加固安全**：实现委托限制、审计日志、危险操作人工确认。
5. **上框架 + 部署**：用 LangGraph/OpenAI SDK 重构，用 FastAPI 包成服务，加上监控（如 Langfuse）和评测。

实战常用工具栈（建立印象即可）：记忆 `mem0` / 沙箱执行 `E2B` / 监控 `Langfuse` / 工具集成 `MCP` / 评测 `DeepEval`。

---

## 15. 术语表

| 术语 | 通俗解释 |
|------|---------|
| LLM | 大语言模型，会「预测下一段文字」的模型 |
| Agent | LLM + 工具 + 循环 + 记忆，能自主完成任务的程序 |
| Tool / Function Calling | 模型按约定格式请求调用某个函数，你的代码去执行 |
| JSON Schema | 描述工具名/参数/类型的「说明书」，给模型看的 |
| ReAct | Reason + Act，思考-行动-观察的循环模式 |
| Observation | 工具执行结果，回喂给模型作为下一步依据 |
| System Prompt | 系统提示词，定义 Agent 身份与规则的「岗位说明书」 |
| Supervisor / 协调者 | 负责拆解任务、委派、汇总的主 Agent |
| Delegate / Handoff | 把任务/控制权交给另一个 Agent |
| 上下文隔离 | 每个 Agent 有独立对话历史，只回传结论 |
| 最小权限 | 只给完成本职所需的最少权限 |
| 白名单 / Default-Deny | 只允许名单内的；不在名单一律拒绝 |
| 权限扩散 | 权限沿委派链被放大，造成失控/安全风险 |
| Prompt Injection | 用恶意文本「注入指令」诱导 Agent 越权行事 |
| Zero Trust | 零信任：每一步都校验，不默认信任任何一方 |
| Capability Token | 能力令牌，带签名/有效期的权限凭证（如 JWT） |
| HITL | Human-in-the-loop，关键步骤需人工确认 |

---

## 16. 常见问题 FAQ

**Q: 没有 API Key 能学吗？**
能。默认 Mock 离线模式会完整跑通主-子协作流程，工具真实执行。配置 `DASHSCOPE_API_KEY` 后自动切真实模型。

**Q: 子 Agent 能不能再带自己的子 Agent（多层委派）？**
技术上可以，但本 demo 用 `MAX_DELEGATION_DEPTH=1` 故意禁止了，目的是让你先理解「为什么要限制委派深度」（防止无限委派/权限扩散）。理解后可自行放开并加更严格的权限校验。

**Q: 为什么主 Agent 自己不直接读写文件，非要委派？**
这是刻意的职责设计：让主 Agent 专注「规划与编排」，把「执行」下放给权限受限的专职子 Agent。这样控制集中、边界清晰、易审计——也是 Supervisor 模式的精髓。

**Q: Mock 模式下模型的「决策」是写死的，那它还有学习意义吗？**
有。Mock 只固定了「模型这一步决定做什么」，而**整个框架（循环、委派、权限网关、工具执行、上下文流转）都是真实运行的**。你看到的协作机制、日志、产物全是真的。换真实模型时，只是「决策」从脚本变成模型生成，其余不变。

**Q: 这个 demo 和单 Agent 版本有什么关系？**
它是单 Agent（ReAct + 工具）的进阶：在「单个 Agent 会用工具」的基础上，叠加了「多个 Agent 协作 + 通信 + 权限边界」。建议先掌握单 Agent，再学这个。

---

> 学完这份手册并完成练习后，你应该能：看懂主流多 Agent 框架在做什么、能从零搭一个 Supervisor 模式的小系统、并且知道如何给它加上合理的权限边界。祝学习顺利，欢迎在此 demo 上尽情改造实验！
