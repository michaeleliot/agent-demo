"""Skills the model can discover and load."""

from pathlib import Path


SKILLS_DIR = Path(__file__).resolve().parent / "skills"
SKILL_CATALOG = {
    "compare-subjects": "Use when the user asks for the same facts about two subjects.",
}

LOAD_SKILL_TOOL = {
    "type": "function",
    "function": {
        "name": "load_skill",
        "description": "Load a procedure from the skill catalog when it fits the task.",
        "parameters": {
            "type": "object",
            "properties": {"name": {"type": "string", "enum": list(SKILL_CATALOG)}},
            "required": ["name"],
            "additionalProperties": False,
        },
    },
}


def load_skill(name: str) -> str:
    if name not in SKILL_CATALOG:
        raise ValueError("Unknown skill.")
    return (SKILLS_DIR / name / "SKILL.md").read_text(encoding="utf-8")
