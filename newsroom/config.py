"""Load and validate config. Every file has a committed `.example` fallback:
config/<name>.yaml wins if it exists, else config/<name>.example.yaml is used."""
from __future__ import annotations

from pathlib import Path

from . import ROOT, miniyaml

CONFIG_DIR = ROOT / "config"

DEFAULT_SETTINGS = {
    "name": "Agent Newsroom",
    "timezone_offset_hours": 0,
    "lookback_hours": 36,
    "min_score": 3,
    "top": 10,
    "keep": 200,
    "output_dir": "out",
    "drafts_dir": "drafts",
    "voice": {"language": "en", "audience": "general readers", "tone": "plain and factual",
              "headline_max": 100, "summary_min": 30, "summary_max": 320, "points_max": 4},
    "writer": {"model": "claude-sonnet-5-5", "effort": "low", "fallbacks": "default",
               "max_attempts": 3, "max_calls": 30},
    "social": {"enabled": True, "per_run": 1},
}


class ConfigError(ValueError):
    pass


def load_yaml(path: Path):
    try:
        return miniyaml.load(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"cannot read {path}: {exc}") from exc


def resolve(name: str, override: str | None = None) -> Path:
    """Path of config/<name>.yaml, falling back to config/<name>.example.yaml."""
    if override:
        p = Path(override)
        return p if p.is_absolute() else ROOT / p
    own = CONFIG_DIR / f"{name}.yaml"
    return own if own.exists() else CONFIG_DIR / f"{name}.example.yaml"


def _merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for k, v in (extra or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def settings(path: str | None = None) -> dict:
    data = load_yaml(resolve("newsroom", path)) or {}
    if not isinstance(data, dict):
        raise ConfigError("newsroom config must be a mapping")
    return _merge(DEFAULT_SETTINGS, data)


def feeds(path: str | None = None) -> dict:
    data = load_yaml(resolve("feeds", path)) or {}
    if not isinstance(data, dict):
        raise ConfigError("feeds config must map tier -> list of feeds")
    for tier, rows in data.items():
        for row in rows or []:
            if not isinstance(row, dict) or "name" not in row or not ("url" in row or "query" in row):
                raise ConfigError(f"feed in tier {tier!r} needs name and url (or query): {row!r}")
    return data


def taxonomy(path: str | None = None) -> dict:
    data = load_yaml(resolve("taxonomy", path)) or {}
    if not isinstance(data, dict) or not isinstance(data.get("scoring"), dict):
        raise ConfigError("taxonomy needs a `scoring` mapping")
    sc = data["scoring"]
    for key in ("weights", "core"):
        if key not in sc:
            raise ConfigError(f"taxonomy.scoring is missing {key!r}")
    ids = [w["id"] for w in data.get("watchlist") or []]
    if len(ids) != len(set(ids)):
        raise ConfigError("duplicate watchlist id")
    topics = set(data.get("topics") or [])
    unknown = [t for t in (sc.get("topic_map") or {}) if topics and t not in topics]
    if unknown:
        raise ConfigError("topic_map has topics not listed in `topics`: " + ", ".join(unknown))
    return data


def agents(path: str | None = None) -> dict:
    p = Path(path) if path else CONFIG_DIR / "agents.yaml"
    data = load_yaml(p if p.is_absolute() else ROOT / p) or {}
    rows = data.get("agents") if isinstance(data, dict) else None
    if not rows:
        raise ConfigError("agents.yaml needs an `agents` list")
    seen = set()
    for row in rows:
        for key in ("id", "emoji", "verb"):
            if not row.get(key):
                raise ConfigError(f"agent {row.get('id', '?')!r} is missing {key!r}")
        for name in [row["id"], *(row.get("aliases") or [])]:
            if name in seen:
                raise ConfigError(f"duplicate agent id or alias: {name}")
            seen.add(name)
    return data
