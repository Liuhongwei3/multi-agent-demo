"""
LLM 客户端封装（真实模型 + 离线 Mock 模拟）
========================================================================
为什么要封装一层？
  - 让上层的 Agent 循环（base_agent.py / supervisor.py）不关心「底层用的是
    真实大模型还是离线脚本」，只面向一个统一接口 client.chat(...) 编程。
  - 这样你没有 API Key 时也能完整跑通「主-子 Agent 协作」的全流程（Mock 模式），
    配上真实 Key 后无需改任何业务代码即可切换到真实模型。

统一接口约定：
  client.chat(messages, tools, role) -> LLMResponse
    LLMResponse.content       : 模型这一步说的话（最终回答时才有内容）
    LLMResponse.tool_calls    : 这一步决定调用的工具列表（ToolCall）
    LLMResponse.raw_message   : 需要追加回 messages 历史的「助手消息」
                                （真实 API 和 Mock 的消息格式略有不同，这里统一吐出）
"""

import json
from dataclasses import dataclass, field
from typing import List, Optional

from config import (
    USE_MOCK_LLM,
    DASHSCOPE_API_KEY,
    QWEN_BASE_URL,
    MODEL_NAME,
)


@dataclass
class ToolCall:
    """一次工具调用的归一化表示（屏蔽真实 API / Mock 的格式差异）。"""
    id: str
    name: str
    arguments: dict


@dataclass
class LLMResponse:
    """一次模型回复的归一化表示。"""
    content: Optional[str]
    tool_calls: List[ToolCall] = field(default_factory=list)
    raw_message: dict = field(default_factory=dict)


# ======================================================================
# 一、真实模型客户端（调用 DashScope Qwen，OpenAI 兼容接口）
# ======================================================================
class RealLLMClient:
    """调用真实 Qwen 模型。逻辑和单 Agent 版本完全一致。"""

    def __init__(self):
        # 延迟导入，避免 Mock 模式下也强依赖 openai 库。
        from openai import OpenAI
        self._client = OpenAI(api_key=DASHSCOPE_API_KEY, base_url=QWEN_BASE_URL)

    def chat(self, messages, tools, role=None) -> LLMResponse:
        # tool_choice="auto"：让模型自己决定要不要调用工具。
        kwargs = dict(model=MODEL_NAME, messages=messages, temperature=0.2)
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        resp = self._client.chat.completions.create(**kwargs)
        msg = resp.choices[0].message

        tool_calls = []
        if msg.tool_calls:
            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments)
                except Exception:
                    args = {}
                tool_calls.append(ToolCall(id=tc.id, name=tc.function.name, arguments=args))

        # 真实 API 的 message 对象可以直接 append 回 messages 历史。
        return LLMResponse(content=msg.content, tool_calls=tool_calls, raw_message=msg)


# ======================================================================
# 二、离线 Mock 客户端（脚本化模拟，纯教学用途，不联网、不花钱）
# ======================================================================
# 设计：根据「当前 Agent 的角色」和「已经执行过的工具次数」来决定下一步动作。
#   - 每个角色有一段固定剧本（先调用哪些工具，最后给什么回答）。
#   - 工具真正会被执行（list_files / read_file 等读的是真实文件），
#     只有「大模型的决策」是脚本写死的，这样你能看到真实的工具输出。
#
# 想换成真实模型？在 .env 里配置 DASHSCOPE_API_KEY 即可自动切换，无需改代码。
# ======================================================================
_MOCK_SCRIPTS = {
    # 主 Agent：依次把任务委派给三个子 Agent，最后汇总。
    "supervisor": [
        {"tool": "delegate", "args": {
            "agent_name": "explorer",
            "task": "列出项目目录结构（max_depth=2），找出关键的 Python 源码文件。",
        }},
        {"tool": "delegate", "args": {
            "agent_name": "reader",
            "task": "阅读 README.md 与关键源码文件，提炼每个文件的职责。",
        }},
        {"tool": "delegate", "args": {
            "agent_name": "reporter",
            "task": "综合探索与阅读的结论，写一份 Markdown 项目分析报告到 report.md。",
        }},
        {"final": (
            "【主 Agent 汇总】我已协调三个子 Agent 完成任务：\n"
            "1) 探索员摸清了项目结构；\n"
            "2) 阅读员提炼了关键文件职责；\n"
            "3) 报告员已把完整分析写入 output/report.md。\n"
            "你可以打开该报告查看详情。"
        )},
    ],
    # 子 Agent：探索员（只读，工具=list_files / search_keyword）
    "explorer": [
        {"tool": "list_files", "args": {"path": ".", "max_depth": 2}},
        {"final": (
            "【探索员】项目是一个「主-子多 Agent」教学 demo，关键文件：\n"
            "- config.py（配置与安全边界）\n"
            "- permissions.py（权限/职责限制模型）\n"
            "- tools.py（底层工具 + 安全检查）\n"
            "- base_agent.py / sub_agents.py（子 Agent）\n"
            "- supervisor.py（主 Agent 与委派通信）"
        )},
    ],
    # 子 Agent：阅读员（只读，工具=read_file）
    "reader": [
        {"tool": "read_file", "args": {"path": "README.md", "max_lines": 40}},
        {"final": (
            "【阅读员】README 说明这是主-子 Agent 协作 demo，重点演示三件事：\n"
            "通信（主 Agent 通过 delegate 工具调用子 Agent）、\n"
            "工具（不同子 Agent 拥有不同工具集）、\n"
            "职责限制（白名单 + 只读/写范围 + 委派范围）。"
        )},
    ],
    # 子 Agent：报告员（可写，工具=write_report，只能写 output/）
    "reporter": [
        {"tool": "write_report", "args": {
            "filename": "report.md",
            "content": (
                "# 项目分析报告（由报告员子 Agent 生成）\n\n"
                "## 概述\n"
                "本项目是一个主-子多 Agent 协作教学 demo。\n\n"
                "## 架构\n"
                "- 主 Agent（Supervisor）：负责拆解需求、委派、汇总，本身不碰文件。\n"
                "- 探索员（Explorer）：只读，负责摸清结构。\n"
                "- 阅读员（Reader）：只读，负责读取与提炼。\n"
                "- 报告员（Reporter）：仅可写 output/ 目录，负责产出报告。\n\n"
                "## 三大学习要点\n"
                "1. 通信：主 Agent 用 delegate 工具调用子 Agent，子 Agent 返回最终结论。\n"
                "2. 工具：每个 Agent 只拿到自己需要的工具子集。\n"
                "3. 职责限制：工具白名单 + 只读优先 + 写范围最小化 + 委派范围收窄。\n"
            ),
        }},
        {"final": "【报告员】报告已写入 output/report.md。"},
    ],
}


class MockLLMClient:
    """离线脚本化模拟客户端。"""

    def chat(self, messages, tools, role=None) -> LLMResponse:
        script = _MOCK_SCRIPTS.get(role, [])
        # 通过「已有的 tool 角色消息数量」判断当前进行到剧本的第几步。
        done = sum(1 for m in messages if _msg_role(m) == "tool")

        if done < len(script):
            step = script[done]
            if "final" in step:
                return self._final(step["final"])
            return self._tool_call(role, done, step["tool"], step["args"])

        # 剧本走完后给一个收尾回答（兜底）。
        return self._final("（Mock）任务已完成。")

    def _tool_call(self, role, idx, name, args) -> LLMResponse:
        call_id = f"call_{role}_{idx}"
        tc = ToolCall(id=call_id, name=name, arguments=args)
        # 组装成 OpenAI 兼容格式的助手消息，方便追加回 messages 历史。
        raw = {
            "role": "assistant",
            "content": None,
            "tool_calls": [{
                "id": call_id,
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)},
            }],
        }
        return LLMResponse(content=None, tool_calls=[tc], raw_message=raw)

    def _final(self, text) -> LLMResponse:
        return LLMResponse(
            content=text,
            tool_calls=[],
            raw_message={"role": "assistant", "content": text},
        )


def _msg_role(message) -> str:
    """兼容 dict 消息和 OpenAI 对象消息，取出 role 字段。"""
    if isinstance(message, dict):
        return message.get("role", "")
    return getattr(message, "role", "")


# ======================================================================
# 工厂函数：根据配置返回对应客户端。整个程序共用一个实例即可。
# ======================================================================
def get_client():
    return MockLLMClient() if USE_MOCK_LLM else RealLLMClient()
