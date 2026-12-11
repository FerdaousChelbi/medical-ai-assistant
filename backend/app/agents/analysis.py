"""Agent 1 — Information Analysis Agent.

Input:  question, short conversation history, user options.
Output: `AnalysisResult` (intent, safety category, concepts, keywords, English
        retrieval queries, clarification need, external-research need).
"""

from __future__ import annotations

import logging
import re

from pydantic import BaseModel, Field

from app.agents import safety
from app.core.exceptions import LLMError
from app.llm.prompts import ANALYSIS_SYSTEM
from app.llm.provider import invoke_structured
from app.schemas.domain import AnalysisResult, Intent, SafetyCategory

logger = logging.getLogger(__name__)


class _AnalysisLLM(BaseModel):
    """Deliberately flat/string-typed schema: easier for small models to fill."""

    intent: str = "general_info"
    safety: str = "safe"
    safety_reason: str = ""
    language: str = "en"
    main_topic: str = ""
    concepts: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    english_query: str = ""
    query_variants: list[str] = Field(default_factory=list)
    information_type: str = "other"
    needs_clarification: bool = False
    clarification_question: str = ""
    needs_external_research: bool = True


_STOPWORDS = set(
    "the a an of in on for to and or with without what which who how is are was were be does do did "
    "can could should would about from by at as it its this that these those vs versus between "
    "le la les des du de un une et ou pour dans sur avec sans quel quelle quels quelles est sont".split()
)


_MENTIONS_DOCUMENTS = re.compile(
    r"\b(uploaded|my (documents?|files?|pdfs?)|knowledge base|this (document|paper|article|pdf)|the (document|pdf)s?|"
    r"mes documents|ce document|base de connaissances|le pdf)\b",
    re.IGNORECASE,
)


def _enum(value: str, enum_cls, default):
    try:
        return enum_cls(value.strip().lower())
    except (ValueError, AttributeError):
        return default


def heuristic_keywords(question: str, limit: int = 8) -> list[str]:
    words = re.findall(r"[A-Za-zÀ-ÿ0-9\-]{3,}", question)
    seen: list[str] = []
    for w in words:
        lw = w.lower()
        if lw not in _STOPWORDS and lw not in seen:
            seen.append(lw)
    return seen[:limit]


def _detect_language(question: str) -> str:
    fr_markers = re.findall(
        r"\b(le|la|les|des|du|une|est|et|je|j'ai|ai|pas|mon|ma|mes|quels?|quelles?|pour|chez|avec|dans|"
        r"traitement|maladie|douleur|maintenant)\b",
        question.lower().replace("’", "'"),
    )
    return "fr" if len(fr_markers) >= 2 or re.search(r"[éèêàùç]", question) else "en"


def fallback_analysis(question: str, reason: str) -> AnalysisResult:
    """Used when the LLM is unavailable: keeps retrieval working with plain keywords."""
    lang = _detect_language(question)
    category = safety.rule_based_category(question) or SafetyCategory.SAFE
    return AnalysisResult(
        intent=Intent.GENERAL_INFO,
        safety=category,
        language=lang,
        main_topic=question[:120],
        keywords=heuristic_keywords(question),
        english_query=question,
        query_variants=[],
        information_type="other",
        safety_reason=f"analysis fallback: {reason}",
    )


def _format_history(history: list[dict]) -> str:
    if not history:
        return "(none)"
    lines = []
    for turn in history[-4:]:
        content = turn.get("content", "")[:400]
        lines.append(f"{turn.get('role', 'user')}: {content}")
    return "\n".join(lines)


def analyze(question: str, history: list[dict], provider: str, document_scope: bool = False) -> tuple[AnalysisResult, list[str]]:
    """Run the analysis. Returns (result, warnings)."""
    warnings: list[str] = []
    if safety.rule_based_category(question) == SafetyCategory.EMERGENCY:
        # Never make someone in a possible emergency wait for a slow model.
        result = fallback_analysis(question, "emergency detected by safety rules")
        result.safety_reason = "Possible emergency detected by rule-based triage"
        return result, warnings
    user_prompt = (
        f"Conversation history (for resolving follow-up questions):\n{_format_history(history)}\n\n"
        f"Current question:\n{question}\n\n"
        + ("The user restricted the search to selected uploaded documents.\n" if document_scope else "")
        + "Return the JSON analysis."
    )
    try:
        raw = invoke_structured(_AnalysisLLM, ANALYSIS_SYSTEM, user_prompt, provider)
    except LLMError as exc:
        logger.warning("Analysis LLM failed, using heuristic fallback: %s", exc)
        result = fallback_analysis(question, "LLM unavailable")
        warnings.append("Question analysis used a keyword fallback because the language model failed.")
        return result, warnings

    llm_safety = _enum(raw.safety, SafetyCategory, SafetyCategory.SAFE)
    final_safety, source = safety.reconcile(question, llm_safety)
    if source == "llm_overridden_no_personal_reference":
        logger.info("LLM safety label %s overridden (no personal reference)", llm_safety)

    english_query = raw.english_query.strip() or question
    variants = [v.strip() for v in raw.query_variants if v and v.strip() and v.strip() != english_query][:2]
    intent = _enum(raw.intent, Intent, Intent.GENERAL_INFO)
    if document_scope:
        intent = Intent.DOCUMENT_QUESTION
    elif intent == Intent.DOCUMENT_QUESTION and not _MENTIONS_DOCUMENTS.search(question):
        # Small models over-use this label; only trust it when the user refers to their documents.
        intent = Intent.GENERAL_INFO

    result = AnalysisResult(
        intent=intent,
        safety=final_safety,
        safety_reason=raw.safety_reason if final_safety != SafetyCategory.SAFE else "",
        language=(raw.language or _detect_language(question))[:5].lower(),
        main_topic=raw.main_topic.strip()[:200],
        concepts=[c.strip() for c in raw.concepts if c.strip()][:6],
        keywords=[k.strip() for k in raw.keywords if k.strip()][:8] or heuristic_keywords(question),
        english_query=english_query[:500],
        query_variants=variants,
        information_type=raw.information_type.strip().lower()[:40] or "other",
        # Only ask for clarification for genuinely short/vague questions — small models over-ask.
        needs_clarification=bool(raw.needs_clarification and raw.clarification_question.strip()
                                 and len(question.split()) < 6 and not history),
        clarification_question=raw.clarification_question.strip(),
        needs_external_research=not document_scope,
    )
    return result, warnings
