"""Read static evidence from the source module of a registered AstrBot handler."""

import ast
import re
from functools import lru_cache
from pathlib import Path

from .help_candidates import prefixed, public_trigger
from .readme import safe_command_phrase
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


def _outer_statements(body):
    """Inspect direct handler statements and try bodies, not conditional branches."""
    for statement in body:
        yield statement
        if isinstance(statement, ast.Try):
            yield from _outer_statements(statement.body)


_USAGE_ACTION = re.compile(r"发送|回复|粘贴|输入|上传|发「|可先发|取消")


def _interaction_notes(function, event_name):
    statements = list(_outer_statements(function.body))
    if _checks_admin(function) or not any(
        isinstance(statement, _FUNCTION) and any(
            isinstance(decoration, ast.Call) and _call_name(decoration.func) == "session_waiter"
            for decoration in statement.decorator_list
        )
        for statement in statements
    ):
        return ()
    notes = {}
    for statement in statements:
        if not isinstance(statement, (ast.Expr, ast.Return)):
            continue
        call = statement.value
        if isinstance(call, ast.Yield):
            call = call.value
        if not (
            isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
            and call.func.attr == "plain_result" and isinstance(call.func.value, ast.Name)
            and call.func.value.id == event_name and len(call.args) == 1 and not call.keywords
            and isinstance(call.args[0], ast.Constant) and type(call.args[0].value) is str
        ):
            continue
        raw = call.args[0].value
        if len(raw) > 1024 or not _USAGE_ACTION.search(raw):
            continue
        for part in re.split(r"[\n。；]+", raw):
            if note := safe_command_phrase(part):
                if not is_management(note):
                    notes[note] = None
    return tuple(notes)[:8]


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
    return prose, tuple(types)[:6], _interaction_notes(function, event_name)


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


def _prefix_candidates(function, initializer, event_name, configured):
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
            and value.args[0].value in ("command_prefix", "cmd_prefix", "prefix")
            and value.args[1].value in ("-", "/", ".", "。", "!", "！", "#")
        ):
            prefixes[field] = (value.args[0].value, value.args[1].value)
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
                setting, default = proven_prefix
                if setting in configured:
                    variants = [text for p in configured[setting] if (text := public_trigger(prefixed(p, key.value)))]
                    if variants:
                        results[variants[0]] = {
                            "text": variants[0], "match": "配置前缀示例",
                            **({"variants": variants} if len(variants) > 1 else {}),
                        }
                else:
                    text = default + key.value
                    results[text] = {
                        "text": text, "match": "默认前缀示例",
                        "condition": "实际前缀与可用性由插件配置决定",
                    }
    return results


def _helper_parts(node, event_name, helpers):
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or len(node.args) != 1 or node.keywords:
        return False
    name = node.func.id
    helper = helpers.get(name)
    if helper is None or not isinstance(node.args[0], ast.Name):
        return False
    function, parameter = helper
    if node.args[0].id != event_name or function.decorator_list:
        return False
    return _split_message(_returned_expression(function), parameter)


def _returned_expression(function):
    body = function.body[1:] if ast.get_docstring(function) is not None else function.body
    if len(body) == 1 and isinstance(body[0], ast.Return):
        return body[0].value
    return None


def _split_message(node, event_name):
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return False
    if node.func.attr != "split" or node.args or len(node.keywords) != 1:
        return False
    keyword = node.keywords[0]
    if keyword.arg != "maxsplit" or not isinstance(keyword.value, ast.Constant) or keyword.value.value != 1:
        return False
    return _message_chain(node.func.value, event_name)


def _message_chain(node, event_name):
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr == "get_message_str" and isinstance(node.func.value, ast.Name):
            return node.func.value.id == event_name and not node.args and not node.keywords
        if node.func.attr == "strip" and not node.args and not node.keywords:
            return _message_chain(node.func.value, event_name)
        if node.func.attr == "removeprefix" and (
            len(node.args) == 1 and not node.keywords
            and isinstance(node.args[0], ast.Constant) and node.args[0].value == "/"
        ):
            return _message_chain(node.func.value, event_name)
    return False


def _first_token(node, event_name, helpers):
    if not isinstance(node, ast.Subscript):
        return False
    slice_ = node.slice
    first_only = (
        isinstance(slice_, ast.Slice) and slice_.lower is None
        and isinstance(slice_.upper, ast.Constant) and slice_.upper.value == 1 and slice_.step is None
    )
    if not first_only:
        return False
    return _split_message(node.value, event_name) or _helper_parts(node.value, event_name, helpers)


def _custom_root(function, module, filter_name):
    custom_filter = next((
        node for node in module.body if isinstance(node, ast.ClassDef) and node.name == filter_name
    ), None)
    if custom_filter is None or not any(_call_name(base) == "CustomFilter" for base in custom_filter.bases):
        return ""
    decorators = [
        node for node in function.decorator_list
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name) and node.func.value.id == "filter"
        and node.func.attr == "custom_filter"
    ]
    if len(decorators) != 1 or not decorators[0].args:
        return ""
    registered_filter = decorators[0].args[0]
    if not isinstance(registered_filter, ast.Name) or registered_filter.id != filter_name:
        return ""

    filter_method = next((
        node for node in custom_filter.body
        if isinstance(node, _FUNCTION) and node.name == "filter"
    ), None)
    args = (*filter_method.args.posonlyargs, *filter_method.args.args) if filter_method else ()
    if len(args) < 2 or args[0].arg != "self":
        return ""
    event_name = args[1].arg

    helpers = {}
    for helper in module.body:
        if not isinstance(helper, _FUNCTION):
            continue
        helper_args = (*helper.args.posonlyargs, *helper.args.args)
        if len(helper_args) == 1 and not (helper.args.kwonlyargs or helper.args.vararg or helper.args.kwarg):
            helpers[helper.name] = (helper, helper_args[0].arg)

    result = _returned_expression(filter_method)
    checks = result.values if isinstance(result, ast.BoolOp) and isinstance(result.op, ast.And) else [result]
    roots = set()
    root_checks = set()
    for node in checks:
        if not isinstance(node, ast.Compare):
            continue
        if len(node.ops) != 1 or not isinstance(node.ops[0], ast.Eq) or len(node.comparators) != 1:
            continue
        match, expected = node.left, node.comparators[0]
        if not _first_token(match, event_name, helpers):
            match, expected = expected, match
            if not _first_token(match, event_name, helpers):
                continue
        if not isinstance(expected, ast.List) or len(expected.elts) != 1:
            continue
        value = expected.elts[0]
        if not isinstance(value, ast.Constant) or not _public_label(value.value):
            continue
        roots.add(value.value)
        root_checks.add(node)
    if not roots:
        return ""
    # All remaining top-level conditions must be recognized session gates.
    for node in checks:
        if node in root_checks:
            continue
        if isinstance(node, ast.Call) and _call_name(node.func) == "bool" and len(node.args) == 1 and not node.keywords:
            arg = node.args[0]
            if isinstance(arg, ast.Attribute) and arg.attr == "is_at_or_wake_command" and isinstance(arg.value, ast.Name) and arg.value.id == event_name:
                continue
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq):
            call, value = node.left, node.comparators[0]
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "get_platform_name" and isinstance(call.func.value, ast.Name) and call.func.value.id == event_name and not call.args and not call.keywords and isinstance(value, ast.Constant) and value.value == "aiocqhttp":
                continue
        return ""
    return next(iter(roots)) if len(roots) == 1 else ""


def _listener_candidates(function, initializer, prefixes):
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
    return results | _prefix_candidates(function, initializer, event_name, prefixes)


@lru_cache(maxsize=8)
def _parse(path, modified_ns, size):
    with path.open("rb") as stream:
        content = stream.read(MAX_SOURCE_BYTES + 1)
    if len(content) > MAX_SOURCE_BYTES:
        return None
    return ast.parse(content)


def plugin_source_evidence(base, directory, module, commands, listeners, custom_handlers=None, prefixes=None):
    """Return only vetted docstrings and semantic cues, never raw Python."""
    if type(directory) is not str or not directory or not re.fullmatch(r"[\w-]+", directory) or type(module) is not str:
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
    custom_handlers = custom_handlers or {}
    wanted = commands | listeners.keys() | custom_handlers.keys()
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
            for text, row in _listener_candidates(function, siblings.get("__init__"), prefixes or {}).items():
                suggestions[text] = {**row, "scope": listeners[name]}
        if name in custom_handlers:
            root = _custom_root(function, tree, custom_handlers[name])
            if root:
                suggestions["/" + root] = {
                    "text": "/" + root, "match": "自定义过滤器",
                    "condition": "需核对插件内部子命令与唤醒规则", "scope": "group",
                }
    return found, list(suggestions.values())[:20]
