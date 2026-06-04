"""
主 Agent（协调者 / Supervisor）
========================================================================
主 Agent 是整个系统的「大脑」，但它本身【不碰文件】——
它唯一的工具是 delegate（委派），通过把子任务交给子 Agent 来完成一切工作。

这正是「主-子 Agent 通信」的核心实现：
  - 主 Agent 在自己的 ReAct 循环里「决定委派给谁、委派什么任务」。
  - delegate 工具被调用时 -> 找到对应子 Agent -> 运行它的 run() -> 拿到它的最终结论。
  - 这个结论作为一条 Observation（tool 消息）回到主 Agent 的上下文，
    主 Agent 据此决定下一步（继续委派 / 给出最终总结）。

把信息从一个子 Agent 传给下一个子 Agent，靠的是主 Agent：
它把上一步的结论「写进下一个子任务的描述里」，实现「经由主 Agent 的间接通信」。

安全要点（职责限制）：
  - delegate 之前会过 check_delegation 网关：只能委派给白名单里的子 Agent。
  - 委派深度受 MAX_DELEGATION_DEPTH 限制：本 demo 只允许 1 层（主 -> 子），
    子 Agent 不能再往下委派，杜绝「无限委派 / 权限放大」。
"""

from config import console, MAX_DELEGATION_DEPTH
from rich.text import Text
from permissions import AgentPermission, check_delegation, PermissionError_
from base_agent import BaseAgent
from prompts import SUPERVISOR_PROMPT


# delegate 工具的「说明书」（给模型看的 JSON Schema）。
# 注意 agent_name 用 enum 限定可选值，进一步降低模型乱委派的概率。
DELEGATE_SCHEMA = {
    "type": "function",
    "function": {
        "name": "delegate",
        "description": "把一个具体子任务委派给某个子 Agent，并拿到它的结论。",
        "parameters": {
            "type": "object",
            "properties": {
                "agent_name": {
                    "type": "string",
                    "enum": ["explorer", "reader", "reporter"],
                    "description": "子 Agent 名称：explorer/reader/reporter",
                },
                "task": {
                    "type": "string",
                    "description": "交给该子 Agent 的具体任务描述（越具体越好）",
                },
            },
            "required": ["agent_name", "task"],
        },
    },
}


class SupervisorAgent(BaseAgent):
    """主 Agent：在 BaseAgent 的 ReAct 循环之上，扩展出 delegate 委派工具。"""

    def __init__(self, client, sub_agents: dict):
        self.sub_agents = sub_agents

        # 主 Agent 的权限：唯一工具是 delegate，可委派给三个子 Agent，自己不可读写文件。
        permission = AgentPermission(
            name="supervisor",
            allowed_tools={"delegate"},
            read_only=True,
            write_scope="",
            can_delegate_to=set(sub_agents.keys()),
        )

        super().__init__(
            name="主Agent(Supervisor)",
            role="supervisor",
            system_prompt=SUPERVISOR_PROMPT,
            permission=permission,
            client=client,
            # 把 delegate 作为「额外工具」注入 BaseAgent。
            extra_tools={"delegate": self._delegate},
            extra_schemas=[DELEGATE_SCHEMA],
        )

    def _delegate(self, agent_name: str, task: str, depth: int = 0) -> str:
        """
        委派实现：被 BaseAgent 当作普通工具调用（名字叫 delegate）。
        返回子 Agent 的最终结论字符串，作为主 Agent 的 Observation。
        """
        # 1) 委派网关：只能委派给白名单内的子 Agent。
        try:
            check_delegation(self.permission, agent_name)
        except PermissionError_ as e:
            return f"委派失败：{e}"

        # 2) 深度限制：防止无限委派 / 权限放大。
        if depth + 1 > MAX_DELEGATION_DEPTH:
            return (
                f"委派失败：已达最大委派深度 {MAX_DELEGATION_DEPTH}，"
                f"不允许继续向下委派。"
            )

        sub = self.sub_agents.get(agent_name)
        if sub is None:
            return f"委派失败：找不到子 Agent「{agent_name}」"

        # 3) 打印一条「委派链」日志，让你直观看到通信发生。
        console.print(Text.assemble(
            ("    " * depth, ""),
            ("📨 委派 ", "bold magenta"),
            (f"{self.name}", "bold white"),
            (" ──▶ ", "magenta"),
            (f"{sub.name}", "bold yellow"),
        ))

        # 4) 真正的「通信」：运行子 Agent，拿回它的最终结论（深度 +1）。
        result = sub.run(task, depth=depth + 1)

        # 5) 把结论交还主 Agent（它会作为 Observation 进入主 Agent 上下文）。
        return f"[来自 {sub.name} 的结论]\n{result}"
