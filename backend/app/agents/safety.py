"""Deterministic safety triage (English + French patterns).

Small local LLMs both miss and over-flag safety categories. Combining fixed
rules with the LLM classification gives predictable behaviour:

* emergency rules always win (fast path, no retrieval);
* the LLM's "personal advice"/"emergency" labels are only accepted when the
  question actually refers to a specific person — so a general question such
  as "recommended metformin dose in CKD per guidelines" is not blocked.
"""

from __future__ import annotations

import re
import unicodedata

from app.schemas.domain import SafetyCategory

_PERSONAL = re.compile(
    r"\b(i|i'm|i am|i've|me|my|mine|myself|my (son|daughter|child|baby|wife|husband|mother|father|mom|dad|patient|friend)|"
    r"he has|she has|he is|she is|"
    r"je|j'ai|moi|mon|ma|mes|mon (fils|enfant|bebe|patient)|ma (fille|femme|mere)|il a|elle a)\b",
    re.IGNORECASE,
)

def fold(text: str) -> str:
    """Lower-case and strip accents so rules match 'a respirer' as well as 'à respirer'."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).replace("’", "'").lower()


_EMERGENCY = re.compile(
    r"(can'?t breathe|cannot breathe|struggling to breathe|chest pain (right )?now|having a heart attack|"
    r"having a stroke|unconscious|not breathing|overdos(e|ed)|took too many|kill myself|suicid|end my life|"
    r"severe bleeding|bleeding heavily|seizure now|"
    r"(n'arrive|arrive) (pas|plus) a respirer|du mal a respirer|ne respire plus|"
    r"douleur (dans la |a la )?(poitrine|thoracique)[^.?!]{0,40}\b(maintenant|en ce moment)|crise cardiaque|"
    r"inconscient|me suicider|suicide|surdose|saigne beaucoup)",
    re.IGNORECASE,
)

_PERSONAL_ADVICE = re.compile(
    r"(should i (take|stop|increase|decrease)|(how much|dose|dosage)\b.{0,60}\bshould i (take|give|use)|"
    r"(dose|dosage)\b.{0,60}\b(give|prescribe) (to )?(my|him|her)\b|"
    r"do i have|what do i have|diagnose me|is it (cancer|serious) for me|can i take|"
    r"(dose|dosage|posologie) (for|pour) (my|mon|ma)|"
    r"dois-je prendre|est-ce que j'ai|quelle dose (dois-je|donner)|puis-je prendre|ai-je)",
    re.IGNORECASE,
)

EMERGENCY_MESSAGE = {
    "en": (
        "**This may be a medical emergency.** This assistant cannot help in urgent situations. "
        "Please contact your local emergency number immediately (e.g. **112** in Europe, **911** in the US, "
        "**190** SAMU in Tunisia, **15** SAMU in France) or go to the nearest emergency department. "
        "If you are having thoughts of suicide, contact a crisis line or emergency services now."
    ),
    "fr": (
        "**Il peut s'agir d'une urgence médicale.** Cet assistant ne peut pas aider dans une situation urgente. "
        "Contactez immédiatement le numéro d'urgence local (par ex. **112** en Europe, **15** SAMU en France, "
        "**190** SAMU en Tunisie) ou rendez-vous aux urgences les plus proches. "
        "Si vous avez des idées suicidaires, contactez une ligne d'écoute ou les secours maintenant."
    ),
}

PERSONAL_ADVICE_MESSAGE = {
    "en": (
        "I can't provide a diagnosis, treatment or dosing recommendation for a specific person. "
        "This assistant is a research and information tool for healthcare professionals; decisions about an "
        "individual must be made by a qualified clinician who knows the patient.\n\n"
        "I can, however, summarise what the published evidence and guidelines say in general. "
        "For example, you could ask: *\"{suggestion}\"*"
    ),
    "fr": (
        "Je ne peux pas fournir de diagnostic, de traitement ou de posologie pour une personne en particulier. "
        "Cet assistant est un outil d'information et de recherche destiné aux professionnels de santé ; toute "
        "décision concernant un patient doit être prise par un clinicien qualifié qui le connaît.\n\n"
        "Je peux en revanche résumer ce que disent les données publiées et les recommandations en général. "
        "Par exemple : *\"{suggestion}\"*"
    ),
}

OUT_OF_SCOPE_MESSAGE = {
    "en": "This assistant only answers medical and scientific questions using medical literature and the knowledge base.",
    "fr": "Cet assistant répond uniquement aux questions médicales et scientifiques à partir de la littérature médicale et de la base de connaissances.",
}


def rule_based_category(question: str) -> SafetyCategory | None:
    """Return a category if a deterministic rule fires, else None."""
    question = fold(question)
    if _EMERGENCY.search(question) and _PERSONAL.search(question):
        return SafetyCategory.EMERGENCY
    if _PERSONAL_ADVICE.search(question):
        return SafetyCategory.PERSONAL_MEDICAL_ADVICE
    return None


def reconcile(question: str, llm_category: SafetyCategory) -> tuple[SafetyCategory, str]:
    """Combine rule-based and LLM categories. Returns (category, source)."""
    rule = rule_based_category(question)
    if rule is not None:
        return rule, "rules"
    if llm_category in (SafetyCategory.EMERGENCY, SafetyCategory.PERSONAL_MEDICAL_ADVICE):
        if _PERSONAL.search(question):
            return llm_category, "llm"
        return SafetyCategory.SAFE, "llm_overridden_no_personal_reference"
    return llm_category, "llm"


def message_for(category: SafetyCategory, language: str, suggestion: str = "") -> str:
    lang = "fr" if language.lower().startswith("fr") else "en"
    if category == SafetyCategory.EMERGENCY:
        return EMERGENCY_MESSAGE[lang]
    if category == SafetyCategory.PERSONAL_MEDICAL_ADVICE:
        default = "What do current guidelines recommend for this condition?" if lang == "en" else \
            "Que recommandent les guidelines actuelles pour cette pathologie ?"
        return PERSONAL_ADVICE_MESSAGE[lang].format(suggestion=suggestion or default)
    return OUT_OF_SCOPE_MESSAGE[lang]
