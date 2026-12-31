"""Shared data models. Plain dataclasses + dicts (JSON on disk) — no framework lock-in."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class Scene:
    text: str                      # narration spoken in this scene
    on_screen_text: str = ""       # short headline shown big on screen
    visual_query: str = ""         # stock-footage search phrase
    chapter: str = ""              # chapter title this scene opens ("" = none)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Scene":
        return cls(
            text=str(d.get("text", "")).strip(),
            on_screen_text=str(d.get("on_screen_text", "")).strip(),
            visual_query=str(d.get("visual_query", "")).strip(),
            chapter=str(d.get("chapter", "")).strip(),
        )


@dataclass
class VideoScript:
    topic: str
    niche: str
    title_candidates: list[str]
    scenes: list[Scene]
    description_draft: str = ""
    sources: list[str] = field(default_factory=list)   # URLs the script is based on — transformative commentary needs sources
    provider: str = "template"

    @property
    def full_text(self) -> str:
        return "\n".join(s.text for s in self.scenes if s.text)

    @property
    def word_count(self) -> int:
        return len(self.full_text.split())

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "VideoScript":
        return cls(
            topic=str(d.get("topic", "")),
            niche=str(d.get("niche", "explainer")),
            title_candidates=list(d.get("title_candidates", [])),
            scenes=[Scene.from_dict(s) for s in d.get("scenes", [])],
            description_draft=str(d.get("description_draft", "")),
            sources=list(d.get("sources", [])),
            provider=str(d.get("provider", "unknown")),
        )


@dataclass
class AssetRecord:
    path: str
    kind: str                      # image | video | music | voice | thumbnail
    source: str                    # pexels | pixabay | wikimedia | generated | user
    license: str                   # e.g. "Pexels License (free)", "CC0 / generated in-house"
    url: str = ""
    scene_index: int = -1

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ComplianceIssue:
    code: str
    severity: str                  # block | warn | info
    message: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ComplianceReport:
    score: int                     # 0-100 (heuristic, see docs/COMPLIANCE.md — never a monetization guarantee)
    publish_blockers: list[ComplianceIssue] = field(default_factory=list)
    warnings: list[ComplianceIssue] = field(default_factory=list)
    checks_passed: list[str] = field(default_factory=list)
    ai_disclosure_required: bool = True
    human_review_required: bool = True
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def publishable(self) -> bool:
        return not self.publish_blockers

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["publishable"] = self.publishable
        return d
