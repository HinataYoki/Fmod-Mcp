"""Local read-only access to the editor skill. No Studio connection is required."""

from pathlib import Path
from typing import Literal, get_args

Section = Literal["index", "authoring", "mcp", "delivery"]


def _skill_dir() -> Path:
    package = Path(__file__).resolve().parents[1]
    bundled = package / "skills" / "fmod-studio"
    if bundled.is_dir():
        return bundled
    # Editable installations keep the skill next to the repository's src directory.
    if package.parent.name == "src" and (package.parents[1] / "pyproject.toml").is_file():
        return package.parents[1] / "skills" / "fmod-studio"
    raise FileNotFoundError("Bundled FMOD Studio skill missing. Reinstall fmod-direct-mcp.")


def register(mcp, client):
    @mcp.tool()
    async def fmod_studio_guide(section: Section = "index") -> dict[str, object]:
        """Start here for FMOD Studio authoring. Read the bundled editor skill offline by section."""
        sections = get_args(Section)
        if section not in sections:
            raise ValueError("Unknown FMOD Studio skill section")
        root = _skill_dir()
        path = root / "SKILL.md" if section == "index" else root / "references" / f"{section}.md"
        content = path.read_text(encoding="utf-8")
        if section == "index":
            content = content.split("\n---\n", 1)[-1].lstrip()
        return {
            "skill": "fmod-studio",
            "access": client.settings.mode,
            "section": section,
            "sections": list(sections),
            "content": content,
        }
