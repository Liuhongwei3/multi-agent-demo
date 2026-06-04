"""
Multi-Agent Demo - 入口文件
========================================================================
一个「主 Agent 管理三个子 Agent」的纯手写多 Agent 教学 demo。

运行方式：
    cd multi_agent_demo
    pip install -r requirements.txt   # 复用上层依赖（openai / python-dotenv / rich）
    python main.py

无需 API Key 也能跑！默认进入 Mock 离线模式，用脚本化方式模拟大模型决策，
让你完整看到「委派通信 / 工具调用 / 权限拦截」的全过程。
想用真实模型：在上层 .env 里配置 DASHSCOPE_API_KEY 即可自动切换。

模块导航（建议按这个顺序阅读源码）：
    config.py      -> 配置与全局安全边界
    permissions.py -> 权限/职责限制模型（重点！）
    tools.py       -> 底层工具 + 路径安全
    llm.py         -> 真实/Mock 两种 LLM 客户端
    prompts.py     -> 各 Agent 的「岗位说明书」
    base_agent.py  -> 通用 ReAct 循环 + 权限网关（重点！）
    sub_agents.py  -> 三个子 Agent 的权限差异（重点！）
    supervisor.py  -> 主 Agent + delegate 委派通信（重点！）
"""

from rich.panel import Panel
from rich.text import Text

from config import console, USE_MOCK_LLM, print_startup_info
from llm import get_client
from sub_agents import build_sub_agents
from supervisor import SupervisorAgent


def print_welcome():
    """打印欢迎信息 + 架构示意，帮助你快速建立整体认知。"""
    arch = Text.assemble(
        ("架构：1 个主 Agent 管理 3 个子 Agent\n\n", "bold white"),
        ("        主Agent(Supervisor)  ", "bold cyan"),
        ("[仅有 delegate 工具]\n", "dim"),
        ("              │ 委派(delegate)\n", "magenta"),
        ("    ┌─────────┼─────────┐\n", "magenta"),
        ("  探索员      阅读员      报告员\n", "bold yellow"),
        ("  只读        只读     仅可写output/\n", "dim"),
        ("  list_files  read_file  write_report\n", "green"),
        ("  search_kw\n\n", "green"),
        ("演示重点：通信(delegate) / 工具(各不相同) / 职责限制(白名单+读写范围)", "bold white"),
    )
    console.print(Panel(arch, title="[bold magenta]Multi-Agent Demo[/bold magenta]",
                        border_style="bright_blue", padding=(1, 2)))


def main():
    print_welcome()
    print_startup_info()

    # 1) 创建共享的 LLM 客户端（Mock 或真实）。
    client = get_client()

    # 2) 构造三个子 Agent，再交给主 Agent 统一管理。
    sub_agents = build_sub_agents(client)
    supervisor = SupervisorAgent(client=client, sub_agents=sub_agents)

    # Mock 模式下，剧本是围绕「分析本项目并生成报告」设计的，给个默认任务即可。
    default_task = "请分析当前项目，并生成一份 Markdown 项目分析报告。"

    if USE_MOCK_LLM:
        console.print("[yellow]当前为 Mock 离线模式：将自动运行一次演示任务。[/yellow]\n")
        supervisor.run(default_task, depth=0)
        console.print("\n[bold green]演示结束。配置 DASHSCOPE_API_KEY 后可换成真实模型并自由提问。[/bold green]")
        return

    # 真实模型模式：进入交互循环，自由提问。
    while True:
        try:
            query = console.input(
                "[bold blue]请输入任务（回车用默认任务，输入 exit 退出）：[/bold blue]\n> "
            ).strip()
            if query.lower() in ("exit", "quit", "q"):
                console.print("[bold magenta]再见！[/bold magenta]")
                break
            supervisor.run(query or default_task, depth=0)
        except KeyboardInterrupt:
            console.print("\n[bold red]已退出[/bold red]")
            break


if __name__ == "__main__":
    main()
