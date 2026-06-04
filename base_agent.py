"""
通用 ReAct Agent 基类
========================================================================
这是「主 Agent」和「子 Agent」共用的执行引擎。它实现了经典的 ReAct 循环：
    思考(Reason) -> 调用工具(Act) -> 观察结果(Observation) -> 再思考 -> ... -> 最终回答

本基类最关键的两点（也是多 Agent 系统的精髓）：
  1. 每个 Agent 只拿到「自己权限内的工具」——别的工具它根本看不到（schema 层面），
     即使硬调用也会被权限网关拦下（执行层面）。这就是「工具」和「职责限制」的落地。
  2. run() 返回一个「最终文本结论」字符串。对主 Agent 来说，子 Agent 就像一个
     「函数」：传入任务，拿到结论。这正是「主-子 Agent 通信」的本质。

为什么用「返回最终结论」而不是「共享全部对话」？
  - 上下文隔离：每个 Agent 有自己独立的 messages（互不污染），
    只有「最终结论」跨越边界传回上级。这能避免上下文爆炸，也更安全
    （子 Agent 的内部思考 / 中间数据不会泄露给上级）。
"""

import json
from rich.panel import Panel
from rich.text import Text

from config import console, MAX_STEPS
from permissions import AgentPermission, check_tool_permission, PermissionError_
from tools import TOOL_REGISTRY, get_schemas_for


class BaseAgent:
    """ReAct Agent 基类。子 Agent 直接用它，主 Agent 通过子类扩展 delegate 工具。"""

    def __init__(
        self,
        name: str,
        role: str,
        system_prompt: str,
        permission: AgentPermission,
        client,
        extra_tools: dict = None,
        extra_schemas: list = None,
    ):
        self.name = name                 # 显示用名字，如「探索员」
        self.role = role                 # 角色 key（Mock 剧本寻址用），如 "explorer"
        self.system_prompt = system_prompt
        self.permission = permission
        self.client = client

        # 1) 工具函数表：默认从全局注册表里，按「白名单」挑出本 Agent 能用的工具。
        #    知识点：不在白名单里的工具，这里压根不会被装进来。
        self.tool_functions = {
            n: f for n, f in TOOL_REGISTRY.items() if n in permission.allowed_tools
        }
        # 主 Agent 的 delegate 这种「特殊工具」通过 extra_tools 注入。
        if extra_tools:
            self.tool_functions.update(extra_tools)

        # 2) 工具 Schema：只把「允许的工具」的说明书告诉模型。
        self.schemas = get_schemas_for(permission.allowed_tools)
        if extra_schemas:
            self.schemas = self.schemas + extra_schemas

    # ------------------------------------------------------------------
    # 核心：运行一次任务，返回最终结论字符串
    # ------------------------------------------------------------------
    def run(self, task: str, depth: int = 0) -> str:
        """
        执行一个任务（task 通常是上级委派来的子任务描述）。
        depth 用于日志缩进，表示当前在委派链的第几层。
        """
        indent = "    " * depth
        self._log_header(indent, task)

        # 每个 Agent 都有自己「独立的」对话历史（上下文隔离的体现）。
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": task},
        ]

        step = 0
        while step < MAX_STEPS:
            step += 1

            # —— Reason：让模型思考下一步 ——
            try:
                resp = self.client.chat(messages=messages, tools=self.schemas, role=self.role)
            except Exception as e:
                console.print(f"{indent}[bold red]模型调用失败: {e}[/bold red]")
                return f"（{self.name} 失败：模型调用异常）"

            # 把模型这一步的回复追加进自己的历史。
            messages.append(resp.raw_message)

            # —— 没有工具调用 = 模型给出最终回答，结束本 Agent ——
            if not resp.tool_calls:
                final = resp.content or "（无内容）"
                self._log_final(indent, final)
                return final

            # —— Act：逐个执行工具调用 ——
            for tc in resp.tool_calls:
                result = self._execute_one_tool(tc, depth)
                # —— Observation：把工具结果塞回自己的上下文，供下一轮思考 ——
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": str(result),
                })

        # 超过最大步数仍未收敛，强制结束（防止死循环 / 成本失控）。
        console.print(f"{indent}[bold red]{self.name} 达到最大步数，强制结束。[/bold red]")
        return f"（{self.name} 未在限定步数内完成）"

    # ------------------------------------------------------------------
    # 执行单个工具调用：先过权限网关，再真正执行
    # ------------------------------------------------------------------
    def _execute_one_tool(self, tc, depth: int) -> str:
        indent = "    " * depth
        console.print(Text.assemble(
            (f"{indent}🔧 {self.name} 调用工具 ", "bold cyan"),
            (tc.name, "bold yellow"),
            (f" 参数={tc.arguments}", "cyan"),
        ))

        # 第一道闸：权限网关。不在白名单里 -> 抛异常 -> 转成 Observation 反馈给模型。
        # 知识点：权限不足不应让程序崩溃，而应让模型「知道自己越权了」从而改用合法策略。
        try:
            check_tool_permission(self.permission, tc.name)
        except PermissionError_ as e:
            console.print(f"{indent}[bold red]⛔ {e}[/bold red]")
            return f"权限错误：{e}"

        func = self.tool_functions.get(tc.name)
        if func is None:
            return f"错误：工具 {tc.name} 不可用"

        # delegate 这类「需要知道委派深度」的工具，按需把 depth 传进去。
        try:
            if tc.name == "delegate":
                result = func(depth=depth, **tc.arguments)
            else:
                result = func(**tc.arguments)
        except TypeError as e:
            result = f"工具参数错误：{e}"
        except Exception as e:
            result = f"工具执行异常：{e}"

        preview = str(result)
        preview = preview[:300] + ("..." if len(preview) > 300 else "")
        console.print(Panel(
            preview,
            title=f"[dim]{self.name} · 工具返回[/dim]",
            border_style="dim",
            padding=(0, 1),
        ))
        return result

    # ------------------------------------------------------------------
    # 日志辅助
    # ------------------------------------------------------------------
    def _log_header(self, indent: str, task: str):
        console.print(Panel.fit(
            f"[bold]{self.name}[/bold] 开始任务\n[dim]权限：{self.permission.describe()}[/dim]\n"
            f"[white]任务：{task}[/white]",
            border_style="bright_blue",
            title="[bold cyan]▶ Agent 启动[/bold cyan]",
        ))

    def _log_final(self, indent: str, final: str):
        console.print(Panel(
            final,
            title=f"[bold green]✓ {self.name} 的结论[/bold green]",
            border_style="green",
            padding=(0, 1),
        ))
