"""
底层工具实现 + 安全检查
========================================================================
这里放的是「真正干活」的函数（Agent 的手和脚）：
  - list_files     ：列目录结构（只读）
  - read_file      ：读文件内容（只读）
  - search_keyword ：搜索关键词（只读）
  - write_report   ：写报告文件（只写到 output/ 目录，唯一的写操作）

两条安全防线（缺一不可）：
  1. 路径安全 _is_path_safe：防止 ../ 逃逸到工作区之外（物理边界）。
  2. 权限白名单（在 base_agent.py 里调用 check_tool_permission）：
     控制「哪个 Agent 能用哪个工具」（逻辑边界 / 职责限制）。

注意：工具本身只负责「正确且安全地执行」，至于「谁能调用它」，
是由上层的权限网关决定的。职责分离，便于你理解每一层在做什么。
"""

import os
from config import WORKSPACE_ROOT, MAX_READ_LINES, OUTPUT_DIR

# 扫描目录时总是跳过的目录，避免噪音和敏感信息。
ALWAYS_IGNORE = {".git", "__pycache__", "node_modules", ".venv", "venv", ".idea", ".vscode"}


def _is_path_safe(path: str) -> bool:
    """
    路径安全检查：把路径转成真实绝对路径后，必须仍在 WORKSPACE_ROOT 之内。
    知识点：os.path.realpath 会解析掉 ../ 和软链接，这样 "../../etc/passwd"
    这类逃逸尝试会被识别出来并拒绝。
    """
    try:
        real_path = os.path.realpath(path)
        return real_path == WORKSPACE_ROOT or real_path.startswith(WORKSPACE_ROOT + os.sep)
    except Exception:
        return False


def _resolve(path: str) -> str:
    """把相对路径解析为工作区内的绝对路径。"""
    if os.path.isabs(path):
        return path
    return os.path.join(WORKSPACE_ROOT, path)


def list_files(path: str = ".", max_depth: int = 2) -> str:
    """工具：列出目录结构（树形字符串，只读）。"""
    abs_path = _resolve(path)
    if not _is_path_safe(abs_path):
        return "错误：路径不安全或超出工作区范围"
    if not os.path.exists(abs_path):
        return f"错误：目录不存在 {path}"

    result_lines = []
    for root, dirs, files in os.walk(abs_path, topdown=True):
        # 修改 dirs 列表即可让 os.walk 不再进入被忽略的目录。
        dirs[:] = [d for d in dirs if d not in ALWAYS_IGNORE]
        depth = root[len(abs_path):].count(os.sep)
        if depth > max_depth:
            continue
        indent = "  " * depth
        result_lines.append(f"{indent}{os.path.basename(root) or os.path.basename(WORKSPACE_ROOT)}/")
        for f in files:
            result_lines.append(f"{indent}  {f}")
    return "\n".join(result_lines) if result_lines else "目录为空"


def read_file(path: str, start_line: int = 1, max_lines: int = None) -> str:
    """工具：读取文件片段（带行号，只读）。限制行数防止 token 爆炸。"""
    if max_lines is None:
        max_lines = MAX_READ_LINES
    abs_path = _resolve(path)
    if not _is_path_safe(abs_path):
        return "错误：路径不安全或超出工作区范围"
    if not os.path.exists(abs_path):
        return f"错误：文件不存在 {path}"
    try:
        with open(abs_path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()
        total = len(lines)
        end_line = min(start_line + max_lines - 1, total)
        body = [f"{i+1:4d}| {lines[i].rstrip()}" for i in range(start_line - 1, end_line)]
        return "\n".join(body) + f"\n\n（共 {total} 行，已显示 {start_line}-{end_line}）"
    except Exception as e:
        return f"读取失败: {str(e)}"


def search_keyword(keyword: str, path: str = ".", file_ext: str = ".py") -> str:
    """工具：在目录中搜索关键词，返回 文件:行号:内容（只读）。"""
    abs_path = _resolve(path)
    if not _is_path_safe(abs_path):
        return "错误：路径不安全或超出工作区范围"
    matches = []
    for root, dirs, files in os.walk(abs_path, topdown=True):
        dirs[:] = [d for d in dirs if d not in ALWAYS_IGNORE]
        for f in files:
            if file_ext and not f.endswith(file_ext):
                continue
            full = os.path.join(root, f)
            try:
                with open(full, "r", encoding="utf-8", errors="ignore") as fh:
                    for i, line in enumerate(fh, 1):
                        if keyword.lower() in line.lower():
                            rel = os.path.relpath(full, WORKSPACE_ROOT)
                            matches.append(f"{rel}:{i}: {line.strip()[:80]}")
            except Exception:
                pass
    return "\n".join(matches[:50]) if matches else "未找到匹配"


def write_report(filename: str, content: str) -> str:
    """
    工具：写报告文件（唯一的写操作，且只能写到 output/ 目录）。

    这是「写范围最小化」的具体实现：
      - 强制把文件放进 OUTPUT_DIR（忽略调用方传来的任何目录部分）。
      - 这样即使模型被诱导写 "../config.py"，也会被 basename 削掉目录，
        再叠加一次路径安全检查，双保险。

    真正「哪个 Agent 能调用 write_report」由权限白名单控制：
    本 demo 只有 Reporter 子 Agent 拥有它。
    """
    # 只取文件名，丢弃任何目录部分，防止越权写到别处。
    safe_name = os.path.basename(filename) or "report.md"
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    abs_path = os.path.join(OUTPUT_DIR, safe_name)

    # 即便如此，仍再做一次路径安全检查（纵深防御）。
    if not _is_path_safe(abs_path):
        return "错误：报告路径不安全，写入被拒绝"
    try:
        with open(abs_path, "w", encoding="utf-8") as f:
            f.write(content)
        rel = os.path.relpath(abs_path, WORKSPACE_ROOT)
        return f"报告已写入：{rel}（{len(content)} 字符）"
    except Exception as e:
        return f"写入失败: {str(e)}"


# ---------------------------------------------------------------------------
# 工具注册表：工具名 -> 实际函数。
# base_agent.py 会根据每个 Agent 的「工具白名单」从这里挑出它能用的工具。
# ---------------------------------------------------------------------------
TOOL_REGISTRY = {
    "list_files": list_files,
    "read_file": read_file,
    "search_keyword": search_keyword,
    "write_report": write_report,
}


# ---------------------------------------------------------------------------
# 工具的 JSON Schema（给大模型看的「工具说明书」）。
# 知识点：description 写得越清楚，模型越不容易调用错参数。
# ---------------------------------------------------------------------------
TOOL_SCHEMAS = {
    "list_files": {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "列出指定目录的文件树结构，用于探索项目结构。",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对或绝对路径，默认当前目录"},
                    "max_depth": {"type": "integer", "description": "最大递归深度，默认2"},
                },
                "required": ["path"],
            },
        },
    },
    "read_file": {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "读取文件内容（带行号）。大文件建议先用 search_keyword 定位。",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "文件路径"},
                    "start_line": {"type": "integer", "description": "起始行，默认1"},
                    "max_lines": {"type": "integer", "description": "最多读几行，默认120"},
                },
                "required": ["path"],
            },
        },
    },
    "search_keyword": {
        "type": "function",
        "function": {
            "name": "search_keyword",
            "description": "在目录中搜索关键词，返回匹配的 文件:行号:内容。",
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {"type": "string", "description": "要搜索的关键词"},
                    "path": {"type": "string", "description": "搜索根目录"},
                    "file_ext": {"type": "string", "description": "文件后缀过滤，默认.py"},
                },
                "required": ["keyword"],
            },
        },
    },
    "write_report": {
        "type": "function",
        "function": {
            "name": "write_report",
            "description": "把最终报告写入 output/ 目录（只能写这个目录）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "filename": {"type": "string", "description": "报告文件名，如 report.md"},
                    "content": {"type": "string", "description": "报告的完整 Markdown 内容"},
                },
                "required": ["filename", "content"],
            },
        },
    },
}


def get_schemas_for(tool_names) -> list:
    """根据工具白名单，挑出对应的 JSON Schema 列表（只把允许的工具告诉模型）。"""
    return [TOOL_SCHEMAS[name] for name in tool_names if name in TOOL_SCHEMAS]
