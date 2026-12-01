"""Command metadata traversal. Handlers and parser methods are never invoked."""

from collections import Counter

from .sanitizer import command_path

_STATE_PRIORITY = {"available": 0, "unknown": 1, "blocked": 2, "disabled": 3}


def restrictive_state(*states):
    return max(states, key=_STATE_PRIORITY.__getitem__)


def command_nodes(adapter, access):
    nodes = {}
    parents = {}
    for handler in adapter.commands():
        try:
            if not adapter.is_message_handler(handler):
                continue
            for node in handler.event_filters:
                if type(node) not in (adapter.command_type, adapter.group_type):
                    continue
                nodes[id(node)] = (handler, node)
                if type(node) is adapter.group_type:
                    for child in node.sub_command_filters:
                        parents[id(child)] = node
        except Exception:
            adapter.debug("command registry row")

    for handler, node in nodes.values():
        try:
            is_group = type(node) is adapter.group_type
            segments = [node.group_name if is_group else node.command_name]
            signatures = [handler.handler_module_path]
            state, permission = adapter.command_gate(handler, node, access)
            visited = {id(node)}
            parent = parents.get(id(node))
            while parent is not None:
                if id(parent) in visited or len(segments) >= 8 or id(parent) not in nodes:
                    state = restrictive_state(state, "unknown")
                    break
                visited.add(id(parent))
                group_handler, _ = nodes[id(parent)]
                segments.append(parent.group_name)
                signatures.append(group_handler.handler_module_path)
                group_state, group_permission = adapter.command_gate(group_handler, parent, access)
                state = restrictive_state(state, group_state)
                if group_permission == "admin":
                    permission = "admin"
                parent = parents.get(id(parent))

            is_subcommand = bool(handler.extras_configs.get("sub_command"))
            if len(segments) == 1 and (is_subcommand or (is_group and node.parent_group is not None)):
                state = restrictive_state(state, "unknown")
            if any(signature != signatures[0] for signature in signatures):
                state = restrictive_state(state, "unknown")
                permission = "admin"

            if not all(type(segment) is str for segment in segments):
                continue
            name = command_path(" ".join(reversed(segments)))
            if name:
                yield handler, name, is_group, state, permission, tuple(segments)
        except Exception:
            adapter.debug("command metadata")


def ambiguous_commands(entries):
    names = Counter(name for name, status in entries if status in ("available", "unknown", "blocked"))
    return {name for name, count in names.items() if count > 1}
