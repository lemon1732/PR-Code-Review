from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import tree_sitter_python as tspython
import tree_sitter_javascript as tsjavascript
import tree_sitter_typescript as tstypescript
import tree_sitter_java as tsjava
import tree_sitter_go as tsgo
from tree_sitter import Language, Node, Parser, Query, QueryCursor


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
    is_internal: bool


@dataclass
class FileContext:
    path: str
    status: str
    diff: str
    full_content: str = ""
    code_suffix: str = ""
    changed_functions: list[FunctionInfo] = field(default_factory=list)
    callers: list[CallerInfo] = field(default_factory=list)
    imports: list[ImportInfo] = field(default_factory=list)


@dataclass
class _LangConfig:
    name: str
    language: Language
    extensions: list[str]
    func_query: str     # finds function/method definitions (capture @name, @func)
    class_query: str    # finds class definitions (capture @name, @class)
    call_query: str     # finds function calls (capture @call)
    import_query: str   # finds imports (capture @module, @name)


# --- Language configuration ---

_PY_LANG = Language(tspython.language())
_JS_LANG = Language(tsjavascript.language())
_TS_LANG = Language(tstypescript.language_typescript())
_TSX_LANG = Language(tstypescript.language_tsx())
_JAVA_LANG = Language(tsjava.language())
_GO_LANG = Language(tsgo.language())

LANG_CONFIGS: dict[str, _LangConfig] = {
    "python": _LangConfig(
        name="python",
        language=_PY_LANG,
        extensions=[".py"],
        func_query="""
            (function_definition name: (identifier) @name) @func
            (decorated_definition
                definition: (function_definition name: (identifier) @name)) @func
        """,
        class_query="(class_definition name: (identifier) @name) @class",
        call_query="""
            (call function: (identifier) @call)
            (call function: (attribute attribute: (identifier) @call))
        """,
        import_query="""
            (import_statement name: (dotted_name) @module)
            (import_from_statement module_name: (_) @module
                name: (dotted_name) @name)
            (import_from_statement module_name: (_) @module)
        """,
    ),
    "javascript": _LangConfig(
        name="javascript",
        language=_JS_LANG,
        extensions=[".js", ".mjs", ".cjs"],
        func_query="""
            (function_declaration name: (identifier) @name) @func
            (method_definition name: (property_identifier) @name) @func
            (arrow_function) @func
        """,
        class_query="(class_declaration name: (identifier) @name) @class",
        call_query="""
            (call_expression function: (identifier) @call)
            (call_expression function: (member_expression property: (property_identifier) @call))
        """,
        import_query="""
            (import_statement source: (string) @module)
            (import_statement source: (string) @module
                specifier: (import_specifier name: (identifier) @name))
        """,
    ),
    "typescript": _LangConfig(
        name="typescript",
        language=_TS_LANG,
        extensions=[".ts"],
        func_query="""
            (function_declaration name: (identifier) @name) @func
            (method_definition name: (property_identifier) @name) @func
            (arrow_function) @func
        """,
        class_query="(class_declaration name: (identifier) @name) @class",
        call_query="""
            (call_expression function: (identifier) @call)
            (call_expression function: (member_expression property: (property_identifier) @call))
        """,
        import_query="""
            (import_statement source: (string) @module)
            (import_statement source: (string) @module
                specifier: (import_specifier name: (identifier) @name))
        """,
    ),
    "tsx": _LangConfig(
        name="tsx",
        language=_TSX_LANG,
        extensions=[".tsx"],
        func_query="""
            (function_declaration name: (identifier) @name) @func
            (method_definition name: (property_identifier) @name) @func
            (arrow_function) @func
        """,
        class_query="(class_declaration name: (identifier) @name) @class",
        call_query="""
            (call_expression function: (identifier) @call)
            (call_expression function: (member_expression property: (property_identifier) @call))
        """,
        import_query="""
            (import_statement source: (string) @module)
            (import_statement source: (string) @module
                specifier: (import_specifier name: (identifier) @name))
        """,
    ),
    "java": _LangConfig(
        name="java",
        language=_JAVA_LANG,
        extensions=[".java"],
        func_query="""
            (method_declaration name: (identifier) @name) @func
            (constructor_declaration name: (identifier) @name) @func
        """,
        class_query="(class_declaration name: (identifier) @name) @class",
        call_query="""
            (method_invocation name: (identifier) @call)
        """,
        import_query="""
            (import_declaration name: (identifier) @name)
        """,
    ),
    "go": _LangConfig(
        name="go",
        language=_GO_LANG,
        extensions=[".go"],
        func_query="""
            (function_declaration name: (identifier) @name) @func
            (method_declaration name: (field_identifier) @name) @func
        """,
        class_query="",  # Go has no classes
        call_query="""
            (call_expression function: (identifier) @call)
            (call_expression function: (selector_expression field: (field_identifier) @call))
        """,
        import_query="""
            (import_declaration
                (import_spec path: (interpreted_string_literal) @module))
            (import_declaration
                (import_spec name: (package_identifier) @name
                    path: (interpreted_string_literal) @module))
        """,
    ),
}

_EXT_MAP: dict[str, _LangConfig] = {}
for cfg in LANG_CONFIGS.values():
    for ext in cfg.extensions:
        _EXT_MAP[ext] = cfg


def _get_lang_config(path: str) -> _LangConfig | None:
    for ext, cfg in _EXT_MAP.items():
        if path.endswith(ext):
            return cfg
    return None


def _is_supported_file(path: str) -> bool:
    return _get_lang_config(path) is not None


def _get_code_suffix(path: str) -> str:
    lang = _get_lang_config(path)
    if lang is None:
        return ""
    return lang.name


# --- Parsing helpers ---

def _parse_source(source: str, lang: _LangConfig) -> Node | None:
    parser = Parser(lang.language)
    tree = parser.parse(source.encode())
    if tree.root_node.has_error:
        return None
    return tree.root_node


def _get_node_lines(node: Node) -> tuple[int, int]:
    """Return (start_line, end_line) 1-based for a tree-sitter node."""
    return node.start_point[0] + 1, node.end_point[0] + 1


def _extract_diff_line_ranges(diff: str) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    for line in diff.split("\n"):
        if line.startswith("@@ "):
            parts = line.split(" ")
            new_info = parts[2]
            if new_info.startswith("+"):
                new_info = new_info[1:]
            pair = new_info.split(",")
            start = int(pair[0])
            count = int(pair[1]) if len(pair) > 1 else 1
            ranges.append((start, start + max(count, 1)))
    return ranges


def _run_query(root: Node, query_str: str, lang: _LangConfig) -> dict[str, list[Node]]:
    """Run a tree-sitter query and return captures grouped by name."""
    q = Query(lang.language, query_str)
    cursor = QueryCursor(q)
    captures: dict[str, list[Node]] = {}
    for name, nodes in cursor.captures(root).items():
        captures[name] = nodes
    return captures


# --- Changed function extraction ---

def extract_changed_functions(source: str, diff: str, lang: _LangConfig) -> list[FunctionInfo]:
    """Find functions that contain changed lines."""
    root = _parse_source(source, lang)
    if root is None:
        return []

    ranges = _extract_diff_line_ranges(diff)
    if not ranges:
        return []

    changed_lines: set[int] = set()
    for s, e in ranges:
        for i in range(s, e):
            changed_lines.add(i)

    # Find all function definitions with their line ranges
    captures = _run_query(root, lang.func_query, lang)
    func_nodes = captures.get("func", [])
    name_nodes = {n.parent: n for n in captures.get("name", [])}

    source_lines = source.split("\n")
    seen: set[str] = set()
    results: list[FunctionInfo] = []

    for node in func_nodes:
        start, end = _get_node_lines(node)

        # Check if any changed line falls within this function
        if not any(start <= ln <= end for ln in changed_lines):
            continue

        # Build full name: Class.method or function_name
        name_node = name_nodes.get(node)
        func_name = name_node.text.decode() if name_node else ""
        cls_node = _find_enclosing_node(root, node, lang, cls_query=True)
        full_name = f"{cls_node.text.decode()}.{func_name}" if cls_node else func_name

        if not full_name or full_name in seen:
            continue
        seen.add(full_name)

        code = "\n".join(source_lines[start - 1 : end])
        results.append(FunctionInfo(name=full_name, start_line=start, end_line=end, code=code))

    return results


def _find_enclosing_node(
    root: Node,
    target: Node,
    lang: _LangConfig,
    *,
    cls_query: bool = False,
) -> Node | None:
    """Find the nearest enclosing class (or function) for a given node."""
    query_str = lang.class_query if cls_query else lang.func_query
    captures = _run_query(root, query_str, lang)
    candidates = captures.get("class" if cls_query else "func", [])
    best: Node | None = None
    for node in candidates:
        ns, ne = _get_node_lines(node)
        ts, te = _get_node_lines(target)
        if ns <= ts and ne >= te:
            if best is None or _get_node_lines(node) > _get_node_lines(best):
                best = node
    return best


# --- Caller detection ---

def find_callers(source: str, changed_func_names: set[str], lang: _LangConfig) -> list[CallerInfo]:
    """Find functions in the same file that call any of the changed functions."""
    root = _parse_source(source, lang)
    if root is None:
        return []

    source_lines = source.split("\n")

    # Collect all function definitions
    captures = _run_query(root, lang.func_query, lang)
    func_nodes = captures.get("func", [])
    name_nodes = {n.parent: n for n in captures.get("name", [])}

    # Build func map: name -> (node, start, end)
    func_map: dict[str, tuple[Node, int, int]] = {}
    for node in func_nodes:
        n = name_nodes.get(node)
        if n:
            func_map[n.text.decode()] = (node, *_get_node_lines(node))

    # For arrow functions without names, skip them as callers
    # Find all calls in the file
    call_captures = _run_query(root, lang.call_query, lang)
    call_nodes = call_captures.get("call", [])

    results: list[CallerInfo] = []
    seen: set[str] = set()

    for func_name, (func_node, fs, fe) in func_map.items():
        if func_name in changed_func_names:
            continue

        called: set[str] = set()
        # Check each call: does it fall within this function's range?
        for call in call_nodes:
            cs, _ce = _get_node_lines(call)
            if fs <= cs <= fe:
                call_name = call.text.decode()
                if call_name in changed_func_names:
                    called.add(call_name)

        if called:
            code = "\n".join(source_lines[fs - 1 : fe])
            results.append(CallerInfo(
                name=func_name,
                start_line=fs,
                end_line=fe,
                code=code,
                calls=sorted(called),
            ))
            seen.add(func_name)

    return results


# --- Import extraction ---

def extract_imports(source: str, lang: _LangConfig) -> list[ImportInfo]:
    """Extract import statements."""
    root = _parse_source(source, lang)
    if root is None:
        return []

    captures = _run_query(root, lang.import_query, lang)
    module_nodes = captures.get("module", [])
    name_nodes = captures.get("name", [])

    results: list[ImportInfo] = []
    for mod in module_nodes:
        mod_text = mod.text.decode().strip("\"'")
        is_internal = mod_text.startswith(".")
        names = [n.text.decode() for n in name_nodes]
        results.append(ImportInfo(
            module=mod_text,
            names=names,
            is_internal=is_internal,
        ))
    return results


# --- File context builder ---

def build_file_context(path: str, status: str, diff: str, full_content: str) -> FileContext:
    """Build a structured context for a single changed file."""
    lang = _get_lang_config(path)
    suffix = lang.name if lang else _code_suffix_from_ext(path)
    ctx = FileContext(path=path, status=status, diff=diff, full_content=full_content, code_suffix=suffix)

    if not lang or not full_content or status == "deleted":
        return ctx

    if len(full_content) > 200_000:
        return ctx

    if status == "added":
        ctx.imports = extract_imports(full_content, lang)
        return ctx

    changed_funcs = extract_changed_functions(full_content, diff, lang)
    ctx.changed_functions = changed_funcs

    if changed_funcs:
        changed_names = {f.name.split(".")[-1] for f in changed_funcs}
        ctx.callers = find_callers(full_content, changed_names, lang)

    ctx.imports = extract_imports(full_content, lang)
    return ctx


def _code_suffix_from_ext(path: str) -> str:
    ext_map = {
        ".html": "html", ".css": "css", ".json": "json",
        ".yaml": "yaml", ".yml": "yaml", ".xml": "xml",
        ".md": "markdown", ".sql": "sql", ".sh": "bash",
        ".dockerfile": "dockerfile",
    }
    for ext, s in ext_map.items():
        if path.endswith(ext):
            return s
    return ""


# --- Prompt formatting ---

def format_context_for_prompt(ctx: FileContext) -> str:
    """Format a FileContext into a prompt-ready string."""
    parts: list[str] = []

    if ctx.status == "deleted":
        parts.append(f"### {ctx.path} (已删除)")
        return "\n".join(parts)

    parts.append(f"### {ctx.path} ({ctx.status})")

    has_ast = bool(ctx.changed_functions or ctx.callers or ctx.imports)

    # Diff
    if ctx.diff:
        diff_limit = 8000 if has_ast else len(ctx.diff)
        parts.append(f"```diff\n{ctx.diff[:diff_limit]}\n```")

    # Full content for files without AST support
    if not has_ast and ctx.full_content:
        content_limit = min(len(ctx.full_content), 15000)
        parts.append(f"\n**完整文件内容：**")
        suffix = ctx.code_suffix
        parts.append(f"```{suffix}\n{ctx.full_content[:content_limit]}\n```")

    # Changed functions
    if ctx.changed_functions:
        parts.append(f"\n**改动涉及的函数（{len(ctx.changed_functions)} 个）：**")
        for func in ctx.changed_functions:
            parts.append(f"\n#### {func.name}() (L{func.start_line}-L{func.end_line})")
            func_limit = min(len(func.code), 4000)
            parts.append(f"```{ctx.code_suffix}\n{func.code[:func_limit]}\n```")

    # Same-file callers
    if ctx.callers:
        parts.append(f"\n**同文件内的调用方（{len(ctx.callers)} 个）：**")
        for caller in ctx.callers:
            called = ", ".join(caller.calls)
            parts.append(f"\n#### {caller.name}() (L{caller.start_line}-L{caller.end_line}) — 调用了 `{called}`")
            caller_limit = min(len(caller.code), 3000)
            parts.append(f"```{ctx.code_suffix}\n{caller.code[:caller_limit]}\n```")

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
