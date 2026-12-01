"""The dashboard edits this plugin's settings through its existing AstrBot config."""

import hashlib
import json
from collections.abc import Mapping

from .config import BOOLEAN_SETTINGS, MAX_QUERY_LIMIT, NUMERIC_SETTINGS, PLUGIN_NAME, Settings
from .sanitizer import command_path, identifier, is_management, reviewed_text

MAX_PUBLIC_RULES = 2048
_EDITABLE_KEYS = frozenset((*BOOLEAN_SETTINGS, *NUMERIC_SETTINGS, "max_capabilities", "public_entries"))
_MISSING = object()


class DashboardError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def valid_public_rule(value):
    if type(value) is not str or len(value) > 210:
        return False
    kind, sep, tail = value.partition(":")
    if not sep:
        return False
    if kind == "plugin":
        return tail == "*" or bool(identifier(tail))
    source, sep, name = tail.partition(":")
    if sep and source == "*" and name == "*":
        return kind in ("tool", "command")
    if not (sep and identifier(source)):
        return False
    if kind == "tool":
        return name == "*" or bool(identifier(name))
    if kind == "command":
        return name == "*" or bool(command_path(name))
    return False


def editable_settings(config):
    settings = Settings.read(config)
    return {
        **{key: getattr(settings, key) for key in (*BOOLEAN_SETTINGS, *NUMERIC_SETTINGS)},
        "max_capabilities": settings.max_capabilities,
        "public_entries": sorted(rule for rule in settings.public_entries if valid_public_rule(rule)),
    }


def revision(settings):
    content = json.dumps(settings, sort_keys=True, ensure_ascii=True).encode("ascii")
    return hashlib.sha256(content).hexdigest()


def validate_patch(payload):
    if not isinstance(payload, dict) or set(payload) != {"revision", "changes"}:
        raise DashboardError("请求格式无效。")
    changes = payload["changes"]
    if not isinstance(changes, dict) or changes.keys() - _EDITABLE_KEYS:
        raise DashboardError("包含无法在此页面修改的设置。")

    for key, value in changes.items():
        if key == "public_entries":
            if (
                not isinstance(value, list)
                or len(value) > MAX_PUBLIC_RULES
                or not all(valid_public_rule(item) for item in value)
            ):
                raise DashboardError("公开规则无效，最多支持 2048 条。")
        elif key == "max_capabilities":
            if value is not None and (type(value) is not int or not 1 <= value <= MAX_QUERY_LIMIT):
                raise DashboardError(f"单次查询条数请留空或填写 1～{MAX_QUERY_LIMIT} 的整数。")
        elif key in BOOLEAN_SETTINGS:
            if type(value) is not bool:
                raise DashboardError("开关设置须为布尔值。")
        else:
            _, minimum, maximum = NUMERIC_SETTINGS[key]
            if type(value) is not int or not minimum <= value <= maximum:
                raise DashboardError(f"数值设置须为 {minimum}～{maximum} 之间的整数。")
    return changes


def dashboard_snapshot(config, discovery):
    if not isinstance(config, Mapping):
        raise DashboardError("插件配置尚未加载，请在插件页重载后再试。", 503)
    settings = editable_settings(config)
    by_name, _ = discovery.plugins()
    plugins = []
    for plugin in by_name.values():
        try:
            name = reviewed_text(getattr(plugin.metadata, "display_name", None), 80)
        except Exception:
            name = ""
        plugins.append({
            "name": plugin.name,
            "label": name or plugin.name,
            "version": plugin.version,
            "active": plugin.active,
            "reserved": plugin.reserved,
            "intro_fixed": plugin.name == PLUGIN_NAME,
            "intro_restricted": is_management(plugin.name),
        })
    plugins.sort(key=lambda row: (not row["active"], row["reserved"], row["label"].casefold(), row["name"]))
    return {"settings": settings, "revision": revision(settings), "plugins": plugins}


def update_dashboard_config(config, payload):
    if not callable(save := getattr(config, "save_config", None)):
        raise DashboardError("插件配置尚未加载，请在插件页重载后再试。", 503)
    changes = validate_patch(payload)
    current = editable_settings(config)
    if type(payload["revision"]) is not str or payload["revision"] != revision(current):
        raise DashboardError("配置已在其他页面更新。请重新读取配置后再保存。", 409)

    patch = dict(changes)
    if "public_entries" in patch:
        selected = sorted(set(patch["public_entries"]))
        if selected == current["public_entries"]:
            del patch["public_entries"]
        else:
            old_rules = config.get("public_entries", [])
            legacy = [item for item in old_rules if not valid_public_rule(item)] if isinstance(old_rules, list) else []
            if len(selected) + len(legacy) > MAX_PUBLIC_RULES:
                raise DashboardError("选中的规则与现有配置合计超过 2048 条。")
            patch["public_entries"] = selected + legacy

    patch = {key: value for key, value in patch.items() if value != current[key]}
    if not patch:
        return
    if "max_capabilities" in patch and patch["max_capabilities"] is None:
        patch["max_capabilities"] = 0
    previous = {key: config.get(key, _MISSING) for key in patch}
    try:
        # The official settings form uses the same merge-and-save method.
        # Keep revision validation and saving in one dashboard event loop turn.
        save(patch)
    except Exception as exc:
        for key, value in previous.items():
            if value is _MISSING:
                config.pop(key, None)
            else:
                config[key] = value
        raise DashboardError("写入插件配置失败，请检查 AstrBot 的存储权限后重试。", 500) from exc
