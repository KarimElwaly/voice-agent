"""Bilingual SOP & FAQ engine with Arabic normalization and single-step gating."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from rapidfuzz import fuzz

log = logging.getLogger(__name__)

_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")
_NON_WORD_RE = re.compile(r"[^\w\u0621-\u064A0-9]+", re.UNICODE)
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_ARABIC_CHARS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي"})


def normalize_text(text: str) -> str:
    """Normalize Arabic & English text for bilingual fuzzy/keyword matching.

    - Strips Arabic diacritics and tatweel (ـ)
    - Normalizes أ/إ/آ -> ا, ة -> ه, ى -> ي
    - Converts Arabic-Indic digits to ASCII
    - Lowercases Latin text and collapses punctuation/whitespace
    """
    if not text:
        return ""
    cleaned = _DIACRITICS_RE.sub("", text)
    cleaned = cleaned.translate(_ARABIC_CHARS).translate(_ARABIC_DIGITS)
    cleaned = cleaned.lower()
    cleaned = _NON_WORD_RE.sub(" ", cleaned)
    return " ".join(cleaned.split())


def _tokenize(normalized: str) -> set[str]:
    """Return meaningful tokens, ignoring lone 'ال' left over from 'الـ <english>'."""
    return {tok for tok in normalized.split() if tok and tok != "ال"}


@dataclass(slots=True)
class SopStep:
    step_number: int
    instruction_ar: str
    instruction_en: str
    success_check: str

    def to_dict(self, total_steps: int, sop_id: str, title_ar: str, title_en: str) -> dict:
        return {
            "sop_id": sop_id,
            "title_ar": title_ar,
            "title_en": title_en,
            "step_number": self.step_number,
            "total_steps": total_steps,
            "instruction_ar": self.instruction_ar,
            "instruction_en": self.instruction_en,
            "success_check": self.success_check,
        }


@dataclass(slots=True)
class SopDocument:
    id: str
    title_ar: str
    title_en: str
    triggers: list[str]
    steps: list[SopStep]
    escalation_note: str

    def to_summary_dict(self) -> dict:
        return {
            "id": self.id,
            "title_ar": self.title_ar,
            "title_en": self.title_en,
            "triggers": self.triggers,
            "total_steps": len(self.steps),
            "steps": [
                {
                    "step_number": s.step_number,
                    "instruction_ar": s.instruction_ar,
                    "instruction_en": s.instruction_en,
                    "success_check": s.success_check,
                }
                for s in self.steps
            ],
            "escalation_note": self.escalation_note,
        }


@dataclass(slots=True)
class SopMatch:
    sop: SopDocument
    score: float
    matched_trigger: str


@dataclass(slots=True)
class FaqEntry:
    id: str
    keywords: list[str] = field(default_factory=list)
    question_ar: str = ""
    question_en: str = ""
    answer_ar: str = ""
    answer_en: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "keywords": self.keywords,
            "question_ar": self.question_ar,
            "question_en": self.question_en,
            "answer_ar": self.answer_ar,
            "answer_en": self.answer_en,
        }


def _score_phrase(norm_query: str, q_tokens: set[str], candidate: str) -> float:
    norm_cand = normalize_text(candidate)
    if not norm_cand or not norm_query:
        return 0.0
    if norm_cand in norm_query:
        return 100.0
    c_tokens = _tokenize(norm_cand)
    overlap_score = 0.0
    if c_tokens and q_tokens:
        overlap = len(q_tokens & c_tokens) / len(c_tokens)
        overlap_score = overlap * 92.0
    fuzzy_set = float(fuzz.token_set_ratio(norm_query, norm_cand))
    fuzzy_sort = float(fuzz.token_sort_ratio(norm_query, norm_cand))
    # Prevent single-token partial noise from dominating unless token overlap agrees
    return max(overlap_score, 0.65 * fuzzy_set + 0.35 * fuzzy_sort)


class SopEngine:
    """Loads structured YAML SOPs and FAQs and retrieves single steps deterministically."""

    def __init__(
        self,
        sops_dir: Path | str = Path("data/sops"),
        faqs_path: Path | str = Path("data/faqs.yaml"),
    ) -> None:
        self.sops_dir = Path(sops_dir)
        self.faqs_path = Path(faqs_path)
        self.sops: dict[str, SopDocument] = {}
        self.faqs: list[FaqEntry] = []
        self.load()

    def load(self) -> None:
        self.sops.clear()
        self.faqs.clear()

        if self.sops_dir.is_dir():
            for path in sorted(self.sops_dir.glob("*.y*ml")):
                raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
                if not raw.get("id"):
                    continue
                steps = [
                    SopStep(
                        step_number=int(s["step_number"]),
                        instruction_ar=str(s["instruction_ar"]).strip(),
                        instruction_en=str(s["instruction_en"]).strip(),
                        success_check=str(s.get("success_check", "")).strip(),
                    )
                    for s in raw.get("steps", [])
                ]
                steps.sort(key=lambda s: s.step_number)
                doc = SopDocument(
                    id=str(raw["id"]).strip(),
                    title_ar=str(raw.get("title_ar", "")).strip(),
                    title_en=str(raw.get("title_en", "")).strip(),
                    triggers=[str(t).strip() for t in raw.get("triggers", []) if str(t).strip()],
                    steps=steps,
                    escalation_note=str(raw.get("escalation_note", "")).strip(),
                )
                self.sops[doc.id] = doc
            log.info("Loaded %d SOP(s) from %s", len(self.sops), self.sops_dir)

        if self.faqs_path.is_file():
            raw_faqs = yaml.safe_load(self.faqs_path.read_text(encoding="utf-8")) or {}
            for entry in raw_faqs.get("faqs", []):
                self.faqs.append(
                    FaqEntry(
                        id=str(entry.get("id", "")).strip(),
                        keywords=[str(k).strip() for k in entry.get("keywords", [])],
                        question_ar=str(entry.get("question_ar", "")).strip(),
                        question_en=str(entry.get("question_en", "")).strip(),
                        answer_ar=str(entry.get("answer_ar", "")).strip(),
                        answer_en=str(entry.get("answer_en", "")).strip(),
                    )
                )
            log.info("Loaded %d FAQ(s) from %s", len(self.faqs), self.faqs_path)

    def match_sop(self, issue_description: str, min_score: float = 52.0) -> SopMatch | None:
        """Match an Arabic, English, or code-switched issue description to one SOP."""
        norm_query = normalize_text(issue_description)
        if not norm_query:
            return None
        q_tokens = _tokenize(norm_query)

        best: SopMatch | None = None
        for sop in self.sops.values():
            candidates = [*sop.triggers, sop.title_ar, sop.title_en]
            for cand in candidates:
                score = _score_phrase(norm_query, q_tokens, cand)
                if best is None or score > best.score:
                    best = SopMatch(sop=sop, score=score, matched_trigger=cand)

        if best is not None and best.score >= min_score:
            return best
        return None

    def get_sop(self, sop_id: str) -> SopDocument | None:
        return self.sops.get(sop_id)

    def get_step(self, sop_id: str, step_number: int) -> dict | None:
        """Return ONLY the requested step (never exposing subsequent steps)."""
        sop = self.sops.get(sop_id)
        if sop is None:
            return None
        for step in sop.steps:
            if step.step_number == step_number:
                return step.to_dict(
                    total_steps=len(sop.steps),
                    sop_id=sop.id,
                    title_ar=sop.title_ar,
                    title_en=sop.title_en,
                )
        return None

    def list_sops(self) -> list[dict]:
        return [doc.to_summary_dict() for doc in self.sops.values()]

    def search_faq(self, query: str, limit: int = 3, min_score: float = 45.0) -> list[dict]:
        norm_query = normalize_text(query)
        if not norm_query:
            return []
        q_tokens = _tokenize(norm_query)
        scored: list[tuple[float, FaqEntry]] = []
        for entry in self.faqs:
            candidates = [*entry.keywords, entry.question_ar, entry.question_en]
            best_score = max(
                (_score_phrase(norm_query, q_tokens, c) for c in candidates), default=0.0
            )
            if best_score >= min_score:
                scored.append((best_score, entry))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [{**entry.to_dict(), "score": round(score, 1)} for score, entry in scored[:limit]]

    def list_faqs(self) -> list[dict]:
        return [entry.to_dict() for entry in self.faqs]
