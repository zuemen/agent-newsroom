"""Signatures: every piece an agent writes ends with one line saying which agent wrote it.

Format (configurable in config/agents.yaml -> signature.template):
    emoji + agent id + verb + source count + reviewer (+ link to the agent's identity card)
e.g.
    — 📰 news-agent · compiled from 3 sources · reviewer: auto · https://github.com/<you>/agent-newsroom/blob/main/AGENTS.md#news-agent
"""
from __future__ import annotations

DEFAULT_TEMPLATE = "— {emoji} {id} · {verb} from {sources} · reviewer: {reviewer} · {card}"


class UnknownAgent(KeyError):
    pass


def find_agent(registry: dict, agent_id: str) -> dict:
    """Look up an agent by id or alias."""
    for row in registry["agents"]:
        if agent_id == row["id"] or agent_id in (row.get("aliases") or []):
            return row
    raise UnknownAgent(f"agent {agent_id!r} is not in the registry (config/agents.yaml)")


def card_url(registry: dict, agent: dict) -> str:
    base = str(registry.get("card_base") or "AGENTS.md").rstrip("#")
    return f"{base}#{agent.get('anchor') or agent['id']}"


def signature(registry: dict, agent_id: str, sources: int, reviewer: str | None = None) -> str:
    """Render the one-line signature for `agent_id`."""
    agent = find_agent(registry, agent_id)
    n = max(0, int(sources))
    template = (registry.get("signature") or {}).get("template") or DEFAULT_TEMPLATE
    return template.format(
        emoji=agent["emoji"], id=agent["id"], name=agent.get("name", agent["id"]), verb=agent["verb"],
        sources=f"{n} source" if n == 1 else f"{n} sources", n=n,
        reviewer=reviewer or agent.get("default_reviewer") or "pending",
        card=card_url(registry, agent), owner=registry.get("owner", ""),
    ).strip()


def _is_signature(line: str, registry: dict) -> bool:
    s = line.strip()
    return any(f"{a['emoji']} {a['id']}" in s for a in registry["agents"])


def strip_signature(text: str, registry: dict) -> str:
    """Remove trailing signature line(s), so signing twice never stacks signatures."""
    lines = text.rstrip().split("\n")
    while lines and (not lines[-1].strip() or _is_signature(lines[-1], registry)):
        lines.pop()
    return "\n".join(lines)


def sign(text: str, registry: dict, agent_id: str, sources: int, reviewer: str | None = None) -> str:
    """Append (or replace) the signature line. Raises UnknownAgent for ids not in the registry."""
    line = signature(registry, agent_id, sources, reviewer)
    body = strip_signature(text, registry)
    return f"{body}\n\n{line}\n" if body else f"{line}\n"


def signed_by(text: str, registry: dict) -> str | None:
    """Agent id of the last signature line, or None if unsigned."""
    for line in reversed(text.rstrip().split("\n")):
        if not line.strip():
            continue
        for a in registry["agents"]:
            if f"{a['emoji']} {a['id']}" in line:
                return a["id"]
        return None
    return None
