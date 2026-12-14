"""Review-only command hints. No config values enter the catalog or the model."""

import re
from collections.abc import Mapping
from itertools import islice

from .sanitizer import USAGE_PREFIXES, command_path, is_management, reviewed_text, usage_trigger

_COMMAND_FIELDS = (
    "command", "commands", "cmd", "cmds", "custom_command", "custom_commands",
    "trigger", "triggers", "trigger_word", "trigger_words", "command_triggers",
    "command_aliases", "cmd_aliases", "command_names", "自定义指令", "指令别名", "触发词",
    "command_settings", "command_config", "trigger_settings", "trigger_config",
)
_PREFIX_FIELDS = ("command_prefixes", "command_prefix", "cmd_prefix", "prefix")
_NAMED_FIELD = re.compile(r"[a-zA-Z]\w{0,40}_(?:commands?|cmds?|trigger_words?|command_aliases)$")
_RESTRICTED = re.compile(
    r"权限|管理员|私有|内部|禁用|启用|密钥|隐藏|重载|退群|授权|调试|"
    r"\b(?:owner|private|internal|debug|superuser|admin|root|secret|token|password|api_key)\b", re.I,
)


def public_trigger(value):
    text = usage_trigger(value)
    body = text.lstrip(USAGE_PREFIXES + "-")
    if not body or len(text) > 48 or body.isdecimal() or _RESTRICTED.search(body):
        return ""
    if not reviewed_text(body, 48) or is_management(body) or _RESTRICTED.search(body.replace("_", " ")):
        return ""
    return text


def _values(raw, *, aliases=False):
    items = raw[:40] if isinstance(raw, (list, tuple)) else [raw]
    for item in items:
        if type(item) is str and len(item) <= 1024:
            for word in re.split(r"[\s,，、;；]+" if aliases else r"[\r\n,，、;；]+", item):
                if word.strip():
                    yield word.strip()


def configured_commands(metadata):
    """Read only named command fields, never reply templates, credentials or arbitrary strings."""
    config = getattr(metadata, "config", None)
    if not isinstance(config, Mapping):
        return {}, []
    prefixes, entries = {}, {}
    for key in _PREFIX_FIELDS:
        if key not in config:
            continue
        usable = {}
        for value in _values(config[key]):
            if (len(value) == 1 and value in USAGE_PREFIXES + "-") or (
                len(value) <= 16 and command_path(value) and public_trigger(value)
            ):
                usable[value] = None
        # An explicitly empty setting overrides any literal default in the source.
        prefixes[key] = tuple(usable)[:20]

    def collect(value, target=""):
        for word in _values(value, aliases=bool(target)):
            if len(entries) >= 40:
                break
            if text := public_trigger(word):
                entries.setdefault(text, target)

    def record(row):
        if row.get("enabled") is False or row.get("admin_only") is True:
            return
        for field in ("command", "cmd", "trigger", "trigger_words", "aliases"):
            collect(row.get(field))

    def settings(section, depth):
        for key in islice(section, 256):
            if type(key) is not str:
                continue
            if key not in _COMMAND_FIELDS and (
                not _NAMED_FIELD.fullmatch(key) or not public_trigger(key.replace("_", " "))
            ):
                continue
            value = section[key]
            if isinstance(value, Mapping):
                if key in ("command_aliases", "cmd_aliases", "指令别名"):
                    for target, raw in islice(value.items(), 64):
                        if public_trigger(target):
                            collect(raw, target)
                elif key in ("commands", "custom_commands", "自定义指令"):
                    for name, raw in islice(value.items(), 64):
                        if not public_trigger(name):
                            continue
                        if isinstance(raw, Mapping):
                            record(raw)
                        elif type(raw) is str:
                            # Trigger-to-reply maps: the value may contain private content.
                            collect(name)
                elif depth == 0:
                    settings(value, 1)
            elif isinstance(value, list):
                for raw in value[:40]:
                    if isinstance(raw, Mapping):
                        record(raw)
                    else:
                        collect(raw)
            else:
                collect(value)

    settings(config, 0)
    return prefixes, list(entries.items())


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

    for text, target in configured:
        if blocked(text) or (target and target not in public) or text in public:
            continue
        yield {"text": text, "match": "配置别名" if target else "配置触发词", "scope": scope,
               **({"description": "同 " + target} if target else {})}

    for name in sorted(public):
        for alias in registered.get(name, ()):
            if alias not in public and not blocked(alias):
                yield {"text": alias, "match": "注册别名", "description": "同 " + name, "scope": scope}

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
