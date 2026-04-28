from __future__ import annotations

import ast
from dataclasses import dataclass, field


@dataclass
class FunctionInfo:
    name: str
    start_line: int
    end_line: int
    code: str


@dataclass
class CallerInfo:
    name: str
    start_line: int
    end_line: int
    code: str
    calls: list[str]


@dataclass
class ImportInfo:
    module: str
    names: list[str]
    is_internal: bool  # from .xxx or from project_xxx


@dataclass
class FileContext:
    path: str
    status: str
    diff: str
    full_content: str = ""
    changed_functions: list[FunctionInfo] = field(default_factory=list)
    callers: list[CallerInfo] = field(default_factory=list)
    imports: list[ImportInfo] = field(default_factory=list)


def _is_python_file(path: str) -> bool:
    return path.endswith(".py")


def _parse_ast(source: str) -> ast.AST | None:
    try:
        return ast.parse(source)
    except SyntaxError:
        return None


def _extract_diff_line_ranges(diff: str) -> list[tuple[int, int]]:
    """Parse unified diff @@ headers to get changed line ranges.

    Returns list of (start, end) line numbers in the new file.
    """
    ranges: list[tuple[int, int]] = []
    for line in diff.split("\n"):
        if line.startswith("@@ "):
            parts = line.split(" ")
            new_info = parts[2]
            if new_info.startswith("+"):
                new_info = new_info[1:]
            # Format: start,count
            pair = new_info.split(",")
            start = int(pair[0])
            count = int(pair[1]) if len(pair) > 1 else 1
            ranges.append((start, start + max(count, 1)))
    return ranges


def _find_enclosing_function(tree: ast.AST, line: int) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    """Find the function definition that contains the given line."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.body:
                func_end = _get_node_end_line(node)
                if node.lineno <= line <= func_end:
                    return node
    return None


def _find_enclosing_class(tree: ast.AST, line: int) -> ast.ClassDef | None:
    """Find the class definition that contains the given line."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            if node.body:
                class_end = _get_node_end_line(node)
                if node.lineno <= line <= class_end:
                    return node
    return None


def _get_node_end_line(node: ast.AST) -> int:
    """Get the last line of an AST node."""
    end = node.end_lineno
    # ast.AST.end_lineno returns Optional[int]
    if end is not None:
        return end
    # Fallback for Python < 3.8 or if end_lineno not available
    last = node.lineno
    for child in ast.walk(node):
        if hasattr(child, "lineno"):
            last = max(last, child.lineno)
    return last


def _get_function_source(source_lines: list[str], node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    start = node.lineno
    end = _get_node_end_line(node)
    return _extract_lines(source_lines, start, end)


def _extract_lines(source_lines: list[str], start: int, end: int) -> str:
    return "\n".join(source_lines[start - 1 : end])


def extract_changed_functions(source: str, diff: str) -> list[FunctionInfo]:
    """Find functions that contain changed lines and return their full source."""
    tree = _parse_ast(source)
    if tree is None:
        return []

    ranges = _extract_diff_line_ranges(diff)
    if not ranges:
        return []

    source_lines = source.split("\n")

    # Collect all lines that are in changed ranges
    changed_lines: set[int] = set()
    for start, end in ranges:
        for i in range(start, end):
            changed_lines.add(i)

    # Find unique enclosing functions
    seen: set[str] = set()
    results: list[FunctionInfo] = []

    for line in sorted(changed_lines):
        func = _find_enclosing_function(tree, line)
        if func is None:
            continue
        cls = _find_enclosing_class(tree, line)
        full_name = f"{cls.name}.{func.name}" if cls else func.name

        if full_name in seen:
            continue
        seen.add(full_name)

        code = _get_function_source(source_lines, func)
        results.append(FunctionInfo(
            name=full_name,
            start_line=func.lineno,
            end_line=_get_node_end_line(func),
            code=code,
        ))

    return results


def find_callers(source: str, changed_func_names: set[str]) -> list[CallerInfo]:
    """Find functions in the same file that call any of the changed functions.

    Only finds direct function name calls (not method calls like obj.func()).
    """
    tree = _parse_ast(source)
    if tree is None:
        return []

    source_lines = source.split("\n")

    # Collect all function definitions first
    all_funcs: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            all_funcs[node.name] = node

    results: list[CallerInfo] = []
    seen: set[str] = set()

    for func_name, func_node in all_funcs.items():
        if func_name in changed_func_names:
            continue  # skip the changed functions themselves

        called: set[str] = set()
        for node in ast.walk(func_node):
            if isinstance(node, ast.Call):
                target = _get_call_name(node)
                if target in changed_func_names:
                    called.add(target)

        if called:
            code = _get_function_source(source_lines, func_node)
            results.append(CallerInfo(
                name=func_name,
                start_line=func_node.lineno,
                end_line=_get_node_end_line(func_node),
                code=code,
                calls=sorted(called),
            ))
            seen.add(func_name)

    return results


def _get_call_name(call_node: ast.Call) -> str | None:
    """Extract the function name from a call node."""
    if isinstance(call_node.func, ast.Name):
        return call_node.func.id
    if isinstance(call_node.func, ast.Attribute):
        return call_node.func.attr
    return None


def extract_imports(source: str) -> list[ImportInfo]:
    """Extract import statements from the file."""
    tree = _parse_ast(source)
    if tree is None:
        return []

    results: list[ImportInfo] = []
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                results.append(ImportInfo(
                    module=alias.name,
                    names=[alias.asname or alias.name],
                    is_internal=False,
                ))
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            is_internal = module.startswith(".")
            names = [alias.name for alias in node.names]
            results.append(ImportInfo(
                module=module,
                names=names,
                is_internal=is_internal,
            ))
    return results


def build_file_context(path: str, status: str, diff: str, full_content: str) -> FileContext:
    """Build a structured context for a single changed file.

    For non-Python files or files where AST parsing fails, returns a
    FileContext with only diff info and no structured analysis.
    """
    ctx = FileContext(path=path, status=status, diff=diff, full_content=full_content)

    if not _is_python_file(path) or not full_content or status == "deleted":
        return ctx

    if len(full_content) > 200_000:
        return ctx  # too large to parse efficiently

    if status == "added":
        ctx.imports = extract_imports(full_content)
        return ctx  # diff already contains the full new file, skip function extraction

    changed_funcs = extract_changed_functions(full_content, diff)
    ctx.changed_functions = changed_funcs

    if changed_funcs:
        changed_names = {f.name.split(".")[-1] for f in changed_funcs}
        ctx.callers = find_callers(full_content, changed_names)

    ctx.imports = extract_imports(full_content)
    return ctx


def format_context_for_prompt(ctx: FileContext) -> str:
    """Format a FileContext into a prompt-ready string."""
    parts: list[str] = []

    if ctx.status == "deleted":
        parts.append(f"### {ctx.path} (已删除)")
        return "\n".join(parts)

    parts.append(f"### {ctx.path} ({ctx.status})")

    is_python = _is_python_file(ctx.path)

    # Diff
    if ctx.diff:
        diff_limit = 8000 if is_python else len(ctx.diff)
        parts.append(f"```diff\n{ctx.diff[:diff_limit]}\n```")

    # Non-Python files: include full content (AST analysis doesn't apply)
    if not is_python and ctx.full_content:
        content_limit = min(len(ctx.full_content), 15000)
        parts.append(f"\n**完整文件内容：**")
        suffix = "html" if ctx.path.endswith(".html") else ""
        parts.append(f"```{suffix}\n{ctx.full_content[:content_limit]}\n```")

    # Changed functions with full source
    if ctx.changed_functions:
        parts.append(f"\n**改动涉及的函数（{len(ctx.changed_functions)} 个）：**")
        for func in ctx.changed_functions:
            parts.append(f"\n#### {func.name}() (L{func.start_line}-L{func.end_line})")
            func_limit = min(len(func.code), 4000)
            parts.append(f"```python\n{func.code[:func_limit]}\n```")

    # Same-file callers
    if ctx.callers:
        parts.append(f"\n**同文件内的调用方（{len(ctx.callers)} 个）：**")
        for caller in ctx.callers:
            called = ", ".join(caller.calls)
            parts.append(f"\n#### {caller.name}() (L{caller.start_line}-L{caller.end_line}) — 调用了 `{called}`")
            caller_limit = min(len(caller.code), 3000)
            parts.append(f"```python\n{caller.code[:caller_limit]}\n```")

    # Import dependencies
    if ctx.imports:
        internal = [i for i in ctx.imports if i.is_internal]
        external = [i for i in ctx.imports if not i.is_internal]
        parts.append(f"\n**依赖关系：**")
        if internal:
            names = [f"`from {i.module} import {', '.join(i.names)}`" for i in internal]
            parts.append(f"- 内部引用：{'; '.join(names)}")
        if external:
            names = [f"`from {i.module} import {', '.join(i.names)}`" for i in external[:10]]
            parts.append(f"- 外部依赖：{'; '.join(names)}")

    return "\n".join(parts)
