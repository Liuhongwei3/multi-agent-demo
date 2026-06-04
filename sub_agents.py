"""
三个子 Agent 的具体配置
========================================================================
这里把「角色 + 提示词 + 权限（工具白名单/读写范围）」组装成具体的子 Agent。

请重点对比三个子 Agent 在 AgentPermission 上的差异——
这正是「职责限制 / 最小权限」在代码里的直接体现：

  探索员 Explorer ：只读，工具 = {list_files, search_keyword}
  阅读员 Reader   ：只读，工具 = {read_file}
  报告员 Reporter ：可写但写范围仅限 output/，工具 = {write_report}

它们彼此「工具不重叠」，谁也越不了谁的界。任何 Agent 想调用白名单外的工具，
都会被 base_agent 里的权限网关当场拒绝。
"""

from config import OUTPUT_DIR
from permissions import AgentPermission
from base_agent import BaseAgent
from prompts import EXPLORER_PROMPT, READER_PROMPT, REPORTER_PROMPT


def build_sub_agents(client) -> dict:
    """
    构造并返回三个子 Agent，键为「角色名」（主 Agent 用这个名字来委派寻址）。
    传入共享的 LLM client，保证整套系统用同一个模型后端。
    """

    # —— 探索员：只读，只能列目录 / 搜索 ——
    explorer = BaseAgent(
        name="探索员(Explorer)",
        role="explorer",
        system_prompt=EXPLORER_PROMPT,
        permission=AgentPermission(
            name="explorer",
            allowed_tools={"list_files", "search_keyword"},
            read_only=True,
            write_scope="",                 # 空 = 完全不允许写
            can_delegate_to=set(),          # 子 Agent 不能再往下委派
        ),
        client=client,
    )

    # —— 阅读员：只读，只能读取文件 ——
    reader = BaseAgent(
        name="阅读员(Reader)",
        role="reader",
        system_prompt=READER_PROMPT,
        permission=AgentPermission(
            name="reader",
            allowed_tools={"read_file"},
            read_only=True,
            write_scope="",
            can_delegate_to=set(),
        ),
        client=client,
    )

    # —— 报告员：唯一可写，但写范围被限制在 output/ ——
    reporter = BaseAgent(
        name="报告员(Reporter)",
        role="reporter",
        system_prompt=REPORTER_PROMPT,
        permission=AgentPermission(
            name="reporter",
            allowed_tools={"write_report"},
            read_only=False,                # 唯一一个可写的子 Agent
            write_scope=OUTPUT_DIR,         # 写范围最小化：只能写这个目录
            can_delegate_to=set(),
        ),
        client=client,
    )

    return {
        "explorer": explorer,
        "reader": reader,
        "reporter": reporter,
    }
