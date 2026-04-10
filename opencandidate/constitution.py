"""
Value constitution loader.

The constitution is the canonical reference for all policy reasoning.
It is explicitly loaded and referenced — never injected as a hidden prompt string.
"""

from __future__ import annotations

import yaml
from functools import lru_cache
from pathlib import Path

CONSTITUTION_PATH = Path(__file__).parent.parent / "constitution" / "values.yaml"


@lru_cache(maxsize=1)
def load_constitution() -> dict:
    with open(CONSTITUTION_PATH) as f:
        return yaml.safe_load(f)


def get_constitution_version() -> str:
    return load_constitution()["metadata"]["version"]


def get_values_text() -> str:
    """Formatted, human-readable summary for inclusion in prompts."""
    data = load_constitution()
    lines = []
    for v in sorted(data["values"], key=lambda x: x["priority"]):
        lines.append(
            f"- {v['label']} (priority {v['priority']}): {v['statement']}"
        )
    return "\n".join(lines)


def get_governance_rules() -> list[str]:
    return load_constitution()["governance_rules"]


def get_forbidden_actions() -> list[str]:
    return load_constitution()["forbidden_actions"]


def get_value_keys() -> list[str]:
    return [v["key"] for v in load_constitution()["values"]]
