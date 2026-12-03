"""Read static evidence from the source module of a registered AstrBot handler."""

import ast
from functools import lru_cache
from pathlib import Path

from .sanitizer import command_path, is_management, reviewed_text

MAX_SOURCE_BYTES = 768 * 1024
_COMPONENTS = {
    "At": "提及成员", "Contact": "联系人名片", "Dice": "骰子", "Face": "表情",
    "Forward": "合并转发", "Image": "图片", "Json": "消息卡片",
    "Markdown": "Markdown 消息", "Music": "音乐分享", "Node": "转发节点",
    "Plain": "纯文本", "Record": "语音或音频", "Rps": "猜拳", "Video": "视频",
}
_EVENT_RESULTS = {"image_result": "图片", "plain_result": "纯文本"}
_FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)
_ADMIN_TESTS = {"is_admin", "is_bot_admin", "is_superuser", "is_owner", "check_permission", "has_permission"}
_RESTRICTED_LABELS = ("权限", "冷却", "设置", "隐藏", "禁用", "启用", "刷新", "全局", "重载")


def _call_name(node):
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def _scope(function):
    """Visit function code without treating nested functions as entry points."""
    pending = list(reversed(function.body))
    while pending:
        node = pending.pop()
        yield node
        if not isinstance(node, (*_FUNCTION, ast.ClassDef, ast.Lambda)):
            pending.extend(reversed(list(ast.iter_child_nodes(node))))


def _docstring(function):
    text = ast.get_docstring(function) or ""
    return tuple(
        note for line in text.splitlines()[:4]
        if (note := reviewed_text(line, 150)) and not is_management(note)
    )[:2]


def _handler_evidence(function, siblings):
    prose = _docstring(function)
    args = (*function.args.posonlyargs, *function.args.args)
    event_name = args[1].arg if len(args) > 1 and args[0].arg == "self" else (args[0].arg if args else "")
    nodes = list(_scope(function))
    types = {}
    delegated_names = set()
    for node in nodes:
        if not isinstance(node, ast.Call):
            continue
        target = node.func
        if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
            if target.value.id == event_name and target.attr in _EVENT_RESULTS:
                types[_EVENT_RESULTS[target.attr]] = None
            elif target.value.id == "self" and target.attr in siblings and target.attr not in delegated_names:
                delegated_names.add(target.attr)
                # Check one directly delegated method for fixed message types.
                for delegated in _scope(siblings[target.attr]):
                    if isinstance(delegated, ast.Call):
                        if component := _COMPONENTS.get(_call_name(delegated.func)):
                            types[component] = None
        if component := _COMPONENTS.get(_call_name(target)):
            types[component] = None
    return prose, tuple(types)[:6]


def _message_text(node, event_name, aliases):
    if isinstance(node, ast.Name):
        return node.id in aliases
    if isinstance(node, ast.Attribute):
        return node.attr == "message_str" and isinstance(node.value, ast.Name) and node.value.id == event_name
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and not (node.args or node.keywords):
        if node.func.attr == "get_message_str":
            return isinstance(node.func.value, ast.Name) and node.func.value.id == event_name
        if node.func.attr in {"strip", "lower", "casefold"}:
            return _message_text(node.func.value, event_name, aliases)
    return False


def _matched_literals(test, event_name, aliases):
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or):
        for child in test.values:
            yield from _matched_literals(child, event_name, aliases)
    elif isinstance(test, ast.Compare) and len(test.ops) == 1:
        rhs = test.comparators[0]
        if _message_text(test.left, event_name, aliases):
            if isinstance(test.ops[0], ast.Eq) and isinstance(rhs, ast.Constant):
                yield rhs.value, "完整匹配"
            elif isinstance(test.ops[0], ast.In) and isinstance(rhs, (ast.Set, ast.List, ast.Tuple)):
                for item in rhs.elts:
                    if isinstance(item, ast.Constant):
                        yield item.value, "完整匹配"
    elif (
        isinstance(test, ast.Call) and isinstance(test.func, ast.Attribute)
        and test.func.attr == "startswith" and len(test.args) == 1 and not test.keywords
        and _message_text(test.func.value, event_name, aliases) and isinstance(test.args[0], ast.Constant)
    ):
        yield test.args[0].value, "前缀匹配"


def _checks_admin(node):
    return any(isinstance(item, ast.Call) and _call_name(item.func) in _ADMIN_TESTS for item in ast.walk(node))


def _public_label(raw):
    return (
        type(raw) is str and 0 < len(raw) <= 48 and not is_management(raw)
        and bool(command_path(raw.removeprefix("/"))) and not any(word in raw for word in _RESTRICTED_LABELS)
    )


def _self_attribute(node):
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self":
        return node.attr
    return ""


def _prefix_candidates(function, initializer, event_name):
    if initializer is None:
        return {}
    prefixes, mappings = {}, {}
    for statement in initializer.body:
        if not isinstance(statement, ast.Assign) or len(statement.targets) != 1:
            continue
        field = _self_attribute(statement.targets[0])
        if not field:
            continue
        value = statement.value
        if isinstance(value, ast.Dict):
            mappings[field] = value
        elif (
            isinstance(value, ast.Call) and _call_name(value.func) == "get"
            and len(value.args) == 2 and all(isinstance(item, ast.Constant) for item in value.args)
            and value.args[0].value in ("command_prefix", "prefix") and value.args[1].value in ("-", "/")
        ):
            prefixes[field] = value.args[1].value
    if not (prefixes and mappings):
        return {}

    aliases = set()
    proven_prefix = ""
    dispatch = set()
    for node in _scope(function):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and _message_text(node.value, event_name, aliases):
                    aliases.add(target.id)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and (
            node.func.attr == "startswith" and len(node.args) == 1 and not node.keywords
            and _message_text(node.func.value, event_name, aliases)
        ):
            proven_prefix = prefixes.get(_self_attribute(node.args[0])) or proven_prefix
        elif isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Name):
            field = _self_attribute(node.value)
            if field in mappings:
                dispatch.add(field)
    if not proven_prefix:
        return {}

    results = {}
    for field, mapping in mappings.items():
        if field not in dispatch:
            continue
        for key in mapping.keys:
            if isinstance(key, ast.Constant) and _public_label(key.value):
                text = proven_prefix + key.value
                results[text] = {
                    "text": text, "match": "默认前缀示例",
                    "condition": "实际前缀与可用性由插件配置决定",
                }
    return results


def _listener_candidates(function, initializer):
    args = (*function.args.posonlyargs, *function.args.args)
    if len(args) < 2 or args[0].arg != "self":
        return {}
    event_name, aliases, results = args[1].arg, set(), {}
    for statement in function.body:
        if isinstance(statement, ast.Assign):
            is_message = _message_text(statement.value, event_name, aliases)
            for target in statement.targets:
                if isinstance(target, ast.Name):
                    if is_message:
                        aliases.add(target.id)
                    else:
                        aliases.discard(target.id)
        branch = statement
        while isinstance(branch, ast.If):
            restricted = any(
                isinstance(item, ast.If) and _checks_admin(item.test) for item in branch.body
            )
            if not restricted:
                conditional = any(_checks_admin(item) for item in branch.body)
                for raw, match in _matched_literals(branch.test, event_name, aliases):
                    if _public_label(raw):
                        row = {"text": raw, "match": match}
                        if conditional:
                            row["condition"] = "含权限条件，需核对"
                        results.setdefault(raw, row)
            branch = branch.orelse[0] if len(branch.orelse) == 1 else None
    return results | _prefix_candidates(function, initializer, event_name)


@lru_cache(maxsize=8)
def _parse(path, modified_ns, size):
    with path.open("rb") as stream:
        content = stream.read(MAX_SOURCE_BYTES + 1)
    if len(content) > MAX_SOURCE_BYTES:
        return None
    return ast.parse(content)


def plugin_source_evidence(base, directory, module, commands, listeners):
    """Return only vetted docstrings and semantic cues, never raw Python."""
    if type(directory) is not str or not directory or not directory.isidentifier() or type(module) is not str:
        return {}, []
    parts = module.split(".")
    if directory not in parts:
        return {}, []
    relative = parts[len(parts) - parts[::-1].index(directory):]
    if not relative or not all(part.isidentifier() for part in relative):
        return {}, []
    try:
        base = Path(base).resolve()
        root = base / directory
        path = root.joinpath(*relative).with_suffix(".py")
        if root.resolve() != root or path.resolve() != path or not path.is_file():
            return {}, []
        stat = path.stat()
        if stat.st_size > MAX_SOURCE_BYTES:
            return {}, []
        tree = _parse(path, stat.st_mtime_ns, stat.st_size)
    except (OSError, ValueError, RuntimeError, SyntaxError):
        return {}, []
    if tree is None:
        return {}, []

    scopes = [tree.body, *(node.body for node in tree.body if isinstance(node, ast.ClassDef))]
    function_index = {}
    wanted = commands | listeners.keys()
    for scope in scopes:
        functions = [node for node in scope if isinstance(node, _FUNCTION)]
        siblings = {node.name: node for node in functions}
        for function in functions:
            if function.name in wanted:
                function_index[function.name] = (
                    None if function.name in function_index else (function, siblings)
                )

    found, suggestions = {}, {}
    for name, match in function_index.items():
        if match is None:
            continue
        function, siblings = match
        if name in commands:
            found[name] = _handler_evidence(function, siblings)
        if name in listeners:
            for text, row in _listener_candidates(function, siblings.get("__init__")).items():
                suggestions[text] = {**row, "scope": listeners[name]}
    return found, list(suggestions.values())[:20]
