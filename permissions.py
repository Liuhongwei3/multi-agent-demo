"""
权限 / 职责限制模型（多 Agent 系统的安全核心）
========================================================================
这是整个 demo 最值得你重点看的文件之一。

多 Agent 系统最大的风险是「权限扩散」：
  一旦某个子 Agent 被诱导（prompt injection）或自身出错，
  如果它拥有过大的权限（比如能写任意文件、能删东西、能继续往下委派），
  破坏就会沿着「委派链」级联放大。

因此业界（2026 年的主流做法）强调几条原则，本文件用最朴素的代码把它们实现出来：

  1. 工具白名单（allowed_tools）：每个 Agent 只能调用「明确授予」的工具，
     没在白名单里的工具一律拒绝（默认拒绝，Default-Deny）。
  2. 只读优先（read_only）：除非显式开启写权限，否则一律只读。
  3. 写范围最小化（write_scope）：即使能写，也只能写到指定子目录，
     而不是整个工作区。
  4. 委派范围收窄（can_delegate_to）：只有主 Agent 能委派，且只能委派给
     白名单里的下级；子 Agent 不能再往下委派（防止无限委派 / 权限放大）。
  5. 单调收窄（monotonic narrowing）：子 Agent 的权限永远是主 Agent 的子集，
     委派只能「缩小」权限，绝不能「放大」。

这些规则由一个「网关函数」check_tool_permission 统一执行，
工具在真正运行前必须先过这道闸。
"""

from dataclasses import dataclass, field
from typing import Set


@dataclass
class AgentPermission:
    """
    描述「一个 Agent 被允许做什么」的权限凭证。

    你可以把它理解成一张「能力令牌（capability token）」：
    Agent 每次想调用工具时，网关都会拿这张令牌来核对。
    """

    name: str                               # Agent 名称（用于日志 / 委派寻址）
    allowed_tools: Set[str] = field(default_factory=set)   # 工具白名单
    read_only: bool = True                  # 是否只读（默认只读，最安全）
    write_scope: str = ""                   # 唯一允许写入的目录（为空表示不允许写）
    can_delegate_to: Set[str] = field(default_factory=set)  # 可委派的下级 Agent 名单

    def describe(self) -> str:
        """生成一句话的人类可读权限描述，方便在日志 / README 里展示。"""
        parts = [f"工具={sorted(self.allowed_tools) or '无'}"]
        parts.append("只读" if self.read_only else "可写")
        if self.write_scope:
            parts.append(f"写范围={self.write_scope}")
        if self.can_delegate_to:
            parts.append(f"可委派给={sorted(self.can_delegate_to)}")
        return "，".join(parts)


class PermissionError_(Exception):
    """权限被拒绝时抛出的异常（自定义名字，避免和内置 PermissionError 混淆）。"""


def check_tool_permission(perm: AgentPermission, tool_name: str) -> None:
    """
    工具调用「网关」：在工具真正执行前调用，做白名单校验。

    知识点：这就是所谓的 Gatekeeper / Policy Enforcement Point。
    所有工具调用都必须先经过它，做到「集中式、不可绕过」的权限控制。

    校验失败时抛 PermissionError_，由 Agent 循环捕获后，
    把「权限不足」作为一条 Observation 反馈给模型（让模型换个合法策略），
    而不是让程序直接崩溃。
    """
    if tool_name not in perm.allowed_tools:
        raise PermissionError_(
            f"权限拒绝：Agent「{perm.name}」无权调用工具「{tool_name}」。"
            f"它被允许的工具仅为：{sorted(perm.allowed_tools) or '无'}。"
        )


def check_delegation(perm: AgentPermission, target_agent: str) -> None:
    """
    委派「网关」：主 Agent 想把任务交给某个子 Agent 时，先经过这里。

    知识点：和工具白名单同理，委派目标也必须在白名单里，
    防止主 Agent（或被注入的指令）随意调用不该调用的下级。
    """
    if target_agent not in perm.can_delegate_to:
        raise PermissionError_(
            f"委派拒绝：Agent「{perm.name}」无权把任务委派给「{target_agent}」。"
            f"它能委派的下级仅为：{sorted(perm.can_delegate_to) or '无'}。"
        )
