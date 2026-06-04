"""
配置模块（多 Agent 版本）
========================================================================
负责：
  1. 加载 .env 配置（API Key、模型名、工作区路径等）
  2. 初始化 Rich Console（美化控制台输出）
  3. 提供路径安全检查所需的工作区根目录

设计要点（与单 Agent 版本一致，方便你对照学习）：
  - 所有 Agent（主 + 3 个子）都共用同一份配置和同一个 Console，
    这样日志输出风格统一，也方便集中管理「全局安全边界」。
  - 是否调用真实大模型由 USE_MOCK_LLM 控制：
      * 没有配置 DASHSCOPE_API_KEY 时，自动进入 Mock（离线模拟）模式，
        这样你不用花钱、不用联网，也能完整跑通「主-子 Agent 协作」的全流程。
      * 配置了真实 Key 后，会自动切换为调用真实 Qwen 模型。
"""

import os
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel

# ====================== Rich 美化输出 ======================
# force_terminal=True 让输出在各种终端/重定向场景下都带颜色，方便教学演示。
console = Console(width=120, force_terminal=True)

# ====================== 加载 .env 配置 ======================
load_dotenv()

# ====================== Qwen / DashScope 配置 ======================
DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY")
MODEL_NAME = os.getenv("MODEL_NAME", "qwen-max")
QWEN_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"

# ====================== 运行模式 ======================
# 只要没有提供「有效的」API Key，就用 Mock 模式（离线脚本化模拟大模型）。
# 你也可以在 .env 里显式写 USE_MOCK_LLM=1 强制使用 Mock 模式。
def _looks_like_real_key(key: str) -> bool:
    """判断是不是一个真实可用的 Key（排除各种占位符，如「sk-你的apikey...」）。"""
    if not key:
        return False
    if not key.startswith("sk-"):
        return False
    # 占位符通常含中文（如「你的」「请」），真实 Key 是纯 ASCII。
    if not key.isascii():
        return False
    return len(key) >= 20


_force_mock = os.getenv("USE_MOCK_LLM", "").strip() in ("1", "true", "True")
USE_MOCK_LLM = _force_mock or (not _looks_like_real_key(DASHSCOPE_API_KEY))

# ====================== 安全边界配置（职责限制的物理基础） ======================
# WORKSPACE_ROOT 是「所有 Agent 能触碰的最外层边界」。
# 任何 Agent、任何工具都不允许访问这个目录之外的文件，这是 Zero Trust 的第一道闸。
# 默认指向本 demo 自己的目录，方便你直接跑起来观察效果。
_default_workspace = os.path.dirname(os.path.abspath(__file__))
_env_workspace = os.getenv("WORKSPACE_ROOT", "").strip()
# 如果 .env 里没配，或配的路径在当前系统上不存在（例如别人留下的 Windows 路径），
# 就退回到本 demo 目录，保证 demo 开箱即用。
if _env_workspace and os.path.isdir(_env_workspace):
    WORKSPACE_ROOT = os.path.realpath(_env_workspace)
else:
    WORKSPACE_ROOT = os.path.realpath(_default_workspace)

# 报告员（Reporter）子 Agent 唯一允许写入的目录。
# 知识点：写权限要「按目录最小化」，而不是给整个工作区的写权限。
OUTPUT_DIR = os.path.join(WORKSPACE_ROOT, "output")

# ReAct 循环的全局上限，防止任何一个 Agent 陷入死循环（成本 / 安全双重保护）。
MAX_STEPS = int(os.getenv("MAX_STEPS", "8"))
MAX_READ_LINES = int(os.getenv("MAX_READ_LINES", "120"))

# 委派链最大深度：主 Agent -> 子 Agent 只允许 1 层。
# 知识点：限制委派深度（chain depth）是防止「无限委派 / 权限扩散」的关键手段。
MAX_DELEGATION_DEPTH = int(os.getenv("MAX_DELEGATION_DEPTH", "1"))


def print_startup_info():
    """打印美化的启动信息，让你一眼看清当前运行配置。"""
    mode_text = "[yellow]Mock 离线模拟[/yellow]" if USE_MOCK_LLM else f"[green]真实模型 {MODEL_NAME}[/green]"
    console.print(Panel.fit(
        f"[bold cyan]运行模式[/bold cyan]: {mode_text}\n"
        f"[bold cyan]工作区[/bold cyan]: [green]{WORKSPACE_ROOT}[/green]\n"
        f"[bold cyan]报告输出目录[/bold cyan]: [green]{OUTPUT_DIR}[/green]\n"
        f"[bold cyan]委派最大深度[/bold cyan]: [magenta]{MAX_DELEGATION_DEPTH}[/magenta]",
        title="[bold magenta]Multi-Agent Demo（主-子 Agent 协作）[/bold magenta]",
        border_style="bright_blue",
    ))
