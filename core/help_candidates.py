"""Review-only command hints. No config values enter the catalog or the model."""

import re
from collections.abc import Mapping
from itertools import islice

from .sanitizer import USAGE_PREFIXES, command_path, is_management, reviewed_text, usage_trigger

_COMMAND_FIELDS = {
    "command", "commands", "cmd", "cmds", "custom_command", "custom_commands",
    "trigger", "triggers", "trigger_word", "trigger_words", "command_triggers",
    "trigger_keyword", "trigger_keywords", "command_names", "command_name", "command_list",
    "自定义指令", "自定义命令", "触发词", "触发关键词", "指令", "命令",
}
_ALIAS_FIELDS = {"command_aliases", "cmd_aliases", "指令别名", "命令别名", "command_alias", "cmd_alias"}
_PREFIX_FIELDS = ("command_prefixes", "command_prefix", "cmd_prefix", "prefix")
_NAMED_FIELD = re.compile(r"([a-z]\w{0,48})_(?:commands?|cmds?|triggers?|trigger_(?:words?|keywords?)|command_aliases)$")
_FIELD_LABEL = re.compile(r"(?:自定义(?:命令|指令)|触发(?:词|关键词|命令|指令)|指令别名|命令别名|(?:指令|命令)名称)(?:列表)?$")
_SKIP_FIELD = re.compile(
    r"(?:^|_)(?:admin|owner|superuser|permission|private|internal|debug|auth|token|secret|key|password|"
    r"blacklist|whitelist|allowlist|denylist|blocked|disabled|ignore|output|reply|replies|prompt|"
    r"response|responses|message|messages|template|templates|regex|pattern|credentials?)(?:_|$)|"
    r"权限|管理员|私有|内部|黑名单|白名单|屏蔽|忽略|回复文案|密码|密钥|调试|正则", re.I,
)
_RESTRICTED = re.compile(
    r"权限|管理员|私有|内部|禁用|启用|密钥|隐藏|重载|退群|授权|调试|"
    r"\b(?:owner|private|internal|debug|superuser|admin|root|secret|token|password|api_key)\b", re.I,
)


def public_trigger(value):
    text = usage_trigger(value)
    body = text.lstrip(USAGE_PREFIXES + "-")
    if not body or len(text) > 48 or body.isdecimal() or _RESTRICTED.search(body):
        return ""
    # A label such as “课表指令” is not a free-form model instruction.
    if not reviewed_text(body.replace("指令", "命令"), 48) or is_management(body) or _RESTRICTED.search(body.replace("_", " ")):
        return ""
    return text


def _values(raw, *, aliases=False):
    items = raw[:64] if isinstance(raw, (list, tuple)) else [raw]
    for item in items:
        if type(item) is str and len(item) <= 2048:
            for word in re.split(r"[\s,，、;；]+" if aliases else r"[\r\n,，、;；]+", item):
                if word.strip():
                    yield word.strip()


def _live_config(metadata):
    # AstrBot normally stores the AstrBotConfig (and its schema) on StarMetadata.
    config = getattr(metadata, "config", None)
    if isinstance(config, Mapping) and config:
        return config
    instance = getattr(metadata, "star_cls", None)
    if instance is not None:
        # Never execute a third-party config property or load arbitrary files.
        fields = getattr(instance, "__dict__", {})
        for key in ("config", "_config", "cfg"):
            if isinstance(fields.get(key), Mapping):
                return fields[key]
    return {}


def configured_commands(metadata, registered=()):
    """Read live values, not schema defaults. Bound traversal and inspect only command fields."""
    config = _live_config(metadata)
    prefixes, entries = {}, {}
    remaining = 2048

    def collect(value, target="", *, split_aliases=False):
        for word in _values(value, aliases=split_aliases):
            if len(entries) >= 100:
                break
            if text := public_trigger(word):
                if target or text not in entries:
                    entries[text] = target

    def record(row, default=""):
        if row.get("enabled") is False or row.get("admin_only") is True:
            return
        # Match only explicit command names, not arbitrary profile IDs or replies.
        target = next((row[key] for key in ("target", "command", "cmd", "command_name")
                       if type(row.get(key)) is str and row[key] in registered), default)
        for field in (*sorted(_COMMAND_FIELDS), "aliases", "alias", "keywords", "keyword"):
            if field in row:
                collect(row[field], target, split_aliases=field in ("aliases", "alias"))

    def walk(section, schema, depth=0, command_section=False):
        nonlocal remaining
        if depth > 5 or remaining <= 0 or section.get("enabled") is False or section.get("admin_only") is True:
            return
        for raw_key in islice(section, 512):
            if remaining <= 0:
                return
            remaining -= 1
            if type(raw_key) is not str or len(raw_key) > 96:
                continue
            key = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", raw_key).lower()
            field = schema.get(raw_key) if isinstance(schema, Mapping) else None
            field = field if isinstance(field, Mapping) else {}
            label = field.get("description")
            label = label.strip() if type(label) is str else ""
            if field.get("invisible") or field.get("secret") or _SKIP_FIELD.search(key) or _SKIP_FIELD.search(label):
                continue
            value = section[raw_key]
            if key in _PREFIX_FIELDS and (key != "prefix" or not depth or command_section):
                usable = {}
                for word in _values(value):
                    if (len(word) == 1 and word in USAGE_PREFIXES + "-") or (
                        len(word) <= 16 and command_path(word) and public_trigger(word)
                    ):
                        usable[word] = None
                prefixes.setdefault(key, tuple(usable)[:20])
                continue
            aliases = key in _ALIAS_FIELDS or (key in ("aliases", "alias") and (command_section or not depth))
            named = _NAMED_FIELD.fullmatch(key) if key not in _COMMAND_FIELDS and not aliases else None
            target_name = named[1] if named and named[1] in registered else ""
            explicit = key in _COMMAND_FIELDS or aliases or named or (
                _FIELD_LABEL.search(label) and "前缀" not in label
            )
            if isinstance(value, Mapping):
                if aliases or label.endswith(("命令别名", "指令别名")):
                    for target, raw in islice(value.items(), 100):
                        if public_trigger(target):
                            collect(raw, target, split_aliases=True)
                elif key in ("commands", "custom_commands", "自定义指令", "自定义命令") and not field.get("items"):
                    for name, raw in islice(value.items(), 64):
                        if not public_trigger(name):
                            continue
                        if isinstance(raw, Mapping):
                            record(raw, name if name in registered else "")
                        elif type(raw) is str:
                            # Trigger-to-reply maps: never copy reply bodies.
                            collect(name)
                else:
                    walk(value, field.get("items"), depth + 1, key in (
                        "commands", "command_settings", "command_config", "trigger_settings", "trigger_config",
                    ))
            elif explicit:
                for raw in value[:64] if isinstance(value, list) else (value,):
                    if isinstance(raw, Mapping):
                        record(raw, target_name)
                    else:
                        collect(raw, target_name)
            elif isinstance(value, list) and field.get("type") == "template_list":
                templates = field.get("templates")
                for row in value[:64]:
                    if not isinstance(row, Mapping):
                        continue
                    template = row.get("__template_key")
                    sub = None
                    if isinstance(templates, Mapping) and templates:
                        spec = templates.get(template) if type(template) is str else None
                        if not isinstance(spec, Mapping):
                            continue
                        sub = spec.get("items")
                    walk(row, sub, depth + 1)

    walk(config, getattr(config, "schema", None))
    return {key: prefixes[key] for key in _PREFIX_FIELDS if key in prefixes}, list(entries.items())


def prefixed(prefix, name):
    return prefix + ("" if prefix in USAGE_PREFIXES + "-" else " ") + name


def command_candidates(configured, prefixes, examples, registered, public, scope):
    """Do not reintroduce hidden registry commands via docs or configuration."""
    hidden = {name.casefold() for name in registered if name not in public}
    for name, aliases in registered.items():
        if name not in public:
            hidden.update(alias.casefold() for alias in aliases)

    def blocked(name):
        path = name.lstrip(USAGE_PREFIXES + "-").casefold().split()
        return any(" ".join(path[:i]) in hidden for i in range(1, len(path) + 1))

    live_aliases = {alias: name for name in sorted(public) for alias in registered.get(name, ())}
    for text, target in configured:
        # Support maps in both directions when one side is a public command.
        if text in public and target and target not in registered:
            text, target = target, text
        if blocked(text) or text in public or (target and blocked(target)):
            continue
        # Some alias maps use a profile ID rather than a canonical name.
        target = live_aliases.get(text, target)
        if target and target not in public:
            if registered:
                continue
            target = ""
        yield {"text": text, "match": "配置别名" if target else "配置触发词", "scope": scope,
               **({"description": "同 " + target, "target": target} if target else {})}

    for name in sorted(public):
        for alias in registered.get(name, ()):
            if alias not in public and not blocked(alias):
                yield {"text": alias, "match": "注册别名", "target": name, "description": "同 " + name, "scope": scope}

    if not prefixes:
        return
    for name, note in examples.items():
        if blocked(name) or not public_trigger(name):
            continue
        variants = [text for prefix in prefixes if (text := public_trigger(prefixed(prefix, name)))]
        if variants:
            yield {"text": variants[0], "match": "配置前缀示例", "scope": scope,
                   **({"variants": variants} if len(variants) > 1 else {}),
                   **({"description": note} if note else {})}
