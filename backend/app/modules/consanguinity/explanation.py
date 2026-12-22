from __future__ import annotations

import json
import os
import re
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from typing import List, Optional, Protocol, Sequence

from pydantic import BaseModel, Field

from .report_builder import (
    format_probability,
    humanize_text,
    humanize_token,
)
from .schemas import Explanation, OffspringRiskAssessmentResponse


EXPLANATION_MAX_CHARS = 4000

BANNED_PHRASES: tuple[str, ...] = (
    "you will have",
    "will be affected",
    "diagnosed with",
    "diagnosis of",
    "guarantee",
    "no risk",
    "zero risk",
    "safe to",
    "should terminate",
    "must",
    "definitely",
    "cured",
)

GENE_STOPLIST: frozenset[str] = frozenset(
    {"DNA", "VCF", "AR", "AD", "PGT"}
)

SYSTEM_PROMPT = (
    "Explain ONLY the provided structured genetic risk assessment facts in "
    "plain language for a person without specialist medical training. "
    "Use only numbers, genes, conditions, classifications, and inheritance "
    "models that appear in the provided facts; never add new ones. "
    "Do not provide a diagnosis, medical directives, or reassurance beyond "
    "the facts. "
    "State that the reported probabilities apply separately to each "
    "pregnancy and that a clinical geneticist or genetic counsellor should "
    "review the assessment. "
    "Mention uncertainty and missing evidence when present in the facts. "
    "Do not include file names, sample names, variant coordinates, variant "
    "identifiers, or raw evidence strings."
)

CLOSING_SENTENCE = (
    "These probabilities apply separately to each pregnancy and are based "
    "only on the provided assessment facts; please review this explanation "
    "with a clinical geneticist or genetic counsellor."
)

_NUMBER_TOKEN_PATTERN = re.compile(
    r"(?<![A-Za-z0-9.])"
    r"(?:<\s*|>\s*)?"
    r"(?:\d+\s*/\s*\d+|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"\s*%?"
    r"(?![A-Za-z0-9])"
)

def _iter_gene_like_tokens(text: str) -> list[str]:
    tokens: list[str] = []
    for match in re.finditer(
        r"(?<![A-Za-z0-9_-])[A-Z][A-Z0-9_-]*(?![A-Za-z0-9_-])",
        text,
    ):
        token = match.group(0)
        if 2 <= len(token) <= 10 and any(
            character.isalnum() for character in token
        ):
            tokens.append(token)
    return tokens


class LlmProvider(Protocol):
    """Injected text-generation interface; no provider client is bundled."""

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        ...


class NullProvider:
    """Default provider that always reports that none is configured."""

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        raise RuntimeError("LLM provider is not configured.")


_llm_provider: LlmProvider = NullProvider()


def set_llm_provider(provider: Optional[LlmProvider]) -> None:
    """Register an injected provider, or reset to the null provider."""

    global _llm_provider
    _llm_provider = provider if provider is not None else NullProvider()


def get_llm_provider() -> LlmProvider:
    """Return the currently registered provider."""

    return _llm_provider


def is_llm_enabled(provider: Optional[LlmProvider] = None) -> bool:
    """LLM explanations require both the env flag and a registered provider."""

    if os.environ.get("GENEGUARD_LLM_ENABLED", "").strip() != "1":
        return False
    active = provider if provider is not None else get_llm_provider()
    return not isinstance(active, NullProvider)


class FactFinding(BaseModel):
    """Grounded per-finding facts allowed for explanation."""

    finding_id: str

    finding_type: Optional[str] = None

    gene: Optional[str] = None

    condition: Optional[str] = None

    inheritance: Optional[str] = None

    classifications: List[str] = Field(default_factory=list)

    eligibility: str

    reason: str

    parent1_status: Optional[str] = None

    parent2_status: Optional[str] = None

    affected_probability: Optional[float] = None

    carrier_probability: Optional[float] = None

    unaffected_probability: Optional[float] = None

    missing_evidence: List[str] = Field(default_factory=list)


class FactVariantDisplay(BaseModel):
    """Display-only uncertain-variant details excluded from prompts."""

    parent: str

    variant_key: str

    variant_display: str


class FactSheet(BaseModel):
    """Minimal grounded facts passed to an explanation provider."""

    findings: List[FactFinding] = Field(default_factory=list)

    counts: dict[str, int] = Field(default_factory=dict)

    limitations: List[str] = Field(default_factory=list)

    allowed_numbers: set[str] = Field(default_factory=set)

    allowed_terms: set[str] = Field(default_factory=set)

    uncertain_variant_displays: dict[str, List[FactVariantDisplay]] = Field(
        default_factory=dict,
        exclude=True,
    )

    display_allowed_terms: set[str] = Field(
        default_factory=set,
        exclude=True,
    )

    display_allowed_numbers: set[str] = Field(
        default_factory=set,
        exclude=True,
    )


class ValidationResult(BaseModel):
    """Outcome of heuristic grounding and safety checks."""

    ok: bool = True

    problems: List[str] = Field(default_factory=list)


def _enum_value(value: object) -> str:
    raw = getattr(value, "value", value)
    return str(raw) if raw is not None else "unknown"


def _probability_value(value: float | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _plain_decimal(value: Decimal) -> str:
    if value == 0:
        return "0"
    text = format(value.normalize(), "f")
    return text


def _probability_forms(value: float) -> set[str]:
    forms: set[str] = set()
    try:
        decimal_value = Decimal(str(value))
    except InvalidOperation:
        return forms
    if not decimal_value.is_finite():
        return forms
    forms.add(_plain_decimal(decimal_value))
    forms.add(str(value))
    percent = decimal_value * 100
    percent_text = _plain_decimal(percent)
    forms.add(percent_text)
    forms.add(f"{percent_text}%")
    forms.add(format_probability(value))
    return forms


def _extract_number_tokens(text: str) -> list[str]:
    return [match.group(0).strip() for match in _NUMBER_TOKEN_PATTERN.finditer(text)]


def _parse_number(token: str) -> Fraction | None:
    cleaned = token.strip()
    cleaned = cleaned.lstrip("<>=").strip()
    if not cleaned:
        return None
    is_percent = cleaned.endswith("%")
    if is_percent:
        cleaned = cleaned[:-1].strip()
    if not cleaned:
        return None
    try:
        if "/" in cleaned:
            numerator_text, denominator_text = cleaned.split("/", 1)
            denominator = int(denominator_text.strip())
            if denominator == 0:
                return None
            value = Fraction(int(numerator_text.strip()), denominator)
        else:
            value = Fraction(
                Decimal(cleaned.replace(",", "").strip())
            )
    except (ValueError, InvalidOperation, ZeroDivisionError):
        return None
    if is_percent:
        value /= 100
    return value


def _normalized_allowed_numbers(fact_sheet: FactSheet) -> set[Fraction]:
    normalized: set[Fraction] = set()
    for entry in (
        fact_sheet.allowed_numbers | fact_sheet.display_allowed_numbers
    ):
        parsed = _parse_number(str(entry))
        if parsed is not None:
            normalized.add(parsed)
    return normalized


def _collect_fact_texts(findings: list[FactFinding], limitations: list[str]) -> list[str]:
    texts = list(limitations)
    for finding in findings:
        for value in (
            finding.gene,
            finding.condition,
            finding.inheritance,
            finding.reason,
            finding.parent1_status,
            finding.parent2_status,
            *finding.classifications,
            *finding.missing_evidence,
        ):
            if value:
                texts.append(str(value))
    return texts


def _add_allowed_term_forms(terms: set[str], value: object | None) -> None:
    if value is None:
        return
    text = str(value).strip()
    if not text:
        return
    for candidate in (text, humanize_text(text), humanize_token(text)):
        if not candidate:
            continue
        terms.add(candidate)
        terms.add(candidate.upper())
        for part in re.split(r"[^A-Za-z0-9]+", candidate):
            if part:
                terms.add(part)
                terms.add(part.upper())


def _collect_allowed_terms(
    findings: list[FactFinding],
    limitations: list[str],
) -> set[str]:
    terms: set[str] = set()
    for finding in findings:
        if finding.gene:
            gene = finding.gene.strip()
            if gene:
                terms.add(gene)
                terms.add(gene.upper())
        for classification in finding.classifications:
            _add_allowed_term_forms(terms, classification)
        eligibility = finding.eligibility
        _add_allowed_term_forms(terms, eligibility)
        for field_value in (
            finding.inheritance,
            finding.parent1_status,
            finding.parent2_status,
        ):
            _add_allowed_term_forms(terms, field_value)
    for text in _collect_fact_texts(findings, limitations):
        for candidate in (str(text), humanize_text(str(text))):
            for token in _iter_gene_like_tokens(candidate):
                terms.add(token)
    return terms


def _collect_display_allowed_terms(
    uncertain_variant_displays: dict[str, List[FactVariantDisplay]],
) -> tuple[set[str], set[str]]:
    """Allow only readable variants of same-response uncertain display text.

    These terms and numbers are kept out of ``allowed_terms`` and
    ``allowed_numbers`` so they are never serialized into the provider prompt;
    they exist solely so the deterministic template using the same response
    facts passes the unchanged validator.
    """

    terms: set[str] = set()
    numbers: set[str] = set()
    for displays in uncertain_variant_displays.values():
        for display in displays:
            _add_allowed_term_forms(terms, display.variant_display)
            numbers.update(
                _extract_number_tokens(display.variant_display)
            )
    return terms, numbers


def build_fact_sheet(
    response: OffspringRiskAssessmentResponse,
) -> FactSheet:
    """Extract only grounded, non-identifying facts from a response."""

    findings = list(response.findings or [])
    risks_by_finding_id: dict[str, object] = {}
    for risk in response.risks or []:
        if risk.finding_id and risk.finding_id not in risks_by_finding_id:
            risks_by_finding_id[risk.finding_id] = risk

    fact_findings: list[FactFinding] = []
    uncertain_variant_displays: dict[str, list[FactVariantDisplay]] = {}
    for finding in findings:
        calculation = finding.calculation
        matched_risk = risks_by_finding_id.get(finding.finding_id)
        finding_type = _enum_value(finding.finding_type)
        is_uncertain_variant_finding = (
            finding_type == "uncertain_variant"
            or _enum_value(finding.reason_code) == "uncertain_classification"
        )
        if is_uncertain_variant_finding:
            displays: list[FactVariantDisplay] = []
            for parent, variants in (
                ("parent1", finding.parent1_variants or []),
                ("parent2", finding.parent2_variants or []),
            ):
                for variant in variants:
                    raw_variant = (
                        variant.variant_id
                        or variant.variant_name
                        or ""
                    )
                    raw_text = str(raw_variant).strip()
                    if not raw_text:
                        continue
                    displays.append(
                        FactVariantDisplay(
                            parent=parent,
                            variant_key=raw_text.casefold(),
                            variant_display=humanize_text(raw_text),
                        )
                    )
            if displays:
                uncertain_variant_displays[finding.finding_id] = displays

        def _probability(
            calculation_attr: str,
            risk_attr: str,
        ) -> float | None:
            value: float | None = None
            if calculation is not None:
                value = getattr(calculation, calculation_attr, None)
            if value is None and matched_risk is not None:
                value = getattr(matched_risk, risk_attr, None)
            return _probability_value(value)

        classifications = sorted(
            {
                _enum_value(variant.classification)
                for variant in (
                    *(finding.parent1_variants or []),
                    *(finding.parent2_variants or []),
                )
            }
        )
        fact_findings.append(
            FactFinding(
                finding_id=finding.finding_id,
                finding_type=finding_type,
                gene=finding.gene,
                condition=finding.condition,
                inheritance=finding.inheritance,
                classifications=classifications,
                eligibility=_enum_value(finding.eligibility),
                reason=finding.reason or "",
                parent1_status=finding.parent1_status,
                parent2_status=finding.parent2_status,
                affected_probability=_probability(
                    "affected_probability",
                    "affected_probability",
                ),
                carrier_probability=_probability(
                    "carrier_probability",
                    "carrier_probability",
                ),
                unaffected_probability=_probability(
                    "unaffected_probability",
                    "unaffected_probability",
                ),
                missing_evidence=list(finding.missing_evidence or []),
            )
        )

    counts = {
        "findings_total": len(findings),
        "calculated_findings": sum(
            1
            for finding in findings
            if _enum_value(finding.eligibility) == "eligible"
        ),
        "not_calculable_findings": sum(
            1
            for finding in findings
            if _enum_value(finding.eligibility) == "not_calculable"
        ),
        "pending_findings": sum(
            1
            for finding in findings
            if _enum_value(finding.eligibility) == "pending_evaluation"
        ),
        "excluded_or_uncertain_findings": sum(
            1
            for finding in findings
            if _enum_value(finding.eligibility) == "excluded"
        ),
        "risks": len(response.risks or []),
        "unclassified_variants": int(
            response.unclassified_variant_count or 0
        ),
        "compound_heterozygous_candidate_pairs": len(
            response.compound_heterozygous_candidates or []
        ),
        "warnings": len(response.warnings or []),
    }

    limitations = list(response.limitations or [])

    allowed_numbers: set[str] = {"1", "2"}
    for count in counts.values():
        allowed_numbers.add(str(count))
    for fact in fact_findings:
        for probability in (
            fact.affected_probability,
            fact.carrier_probability,
            fact.unaffected_probability,
        ):
            if probability is not None:
                allowed_numbers.update(_probability_forms(probability))
    for text in _collect_fact_texts(fact_findings, limitations):
        allowed_numbers.update(_extract_number_tokens(text))

    allowed_terms = _collect_allowed_terms(fact_findings, limitations)
    (
        display_allowed_terms,
        display_allowed_numbers,
    ) = _collect_display_allowed_terms(uncertain_variant_displays)

    return FactSheet(
        findings=fact_findings,
        counts=counts,
        limitations=limitations,
        allowed_numbers=allowed_numbers,
        allowed_terms=allowed_terms,
        uncertain_variant_displays=uncertain_variant_displays,
        display_allowed_terms=display_allowed_terms,
        display_allowed_numbers=display_allowed_numbers,
    )


def _fact_sheet_json(fact_sheet: FactSheet) -> str:
    payload = fact_sheet.model_dump(mode="json")
    payload["allowed_numbers"] = sorted(fact_sheet.allowed_numbers)
    payload["allowed_terms"] = sorted(fact_sheet.allowed_terms)
    return json.dumps(payload, sort_keys=True, indent=2)


def build_prompts(fact_sheet: FactSheet) -> tuple[str, str]:
    """Return the fixed system prompt and JSON user prompt."""

    return SYSTEM_PROMPT, _fact_sheet_json(fact_sheet)


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def validate_explanation(
    text: object,
    fact_sheet: FactSheet,
) -> ValidationResult:
    """Heuristically verify that text stays within the fact sheet."""

    if not isinstance(text, str):
        return ValidationResult(
            ok=False,
            problems=["Explanation must be text."],
        )

    problems: list[str] = []
    if not text.strip():
        problems.append("Explanation is empty.")
    if len(text) > EXPLANATION_MAX_CHARS:
        problems.append(
            "Explanation exceeds the 4000-character limit."
        )

    allowed_numbers = _normalized_allowed_numbers(fact_sheet)
    seen_numbers: set[str] = set()
    for token in _extract_number_tokens(text):
        if token in seen_numbers:
            continue
        seen_numbers.add(token)
        parsed = _parse_number(token)
        if parsed is None or parsed not in allowed_numbers:
            problems.append(
                f"Unsupported number in explanation: {token}."
            )

    allowed_terms = {
        term.upper()
        for term in (
            fact_sheet.allowed_terms | fact_sheet.display_allowed_terms
        )
    }
    seen_terms: set[str] = set()
    for token in _iter_gene_like_tokens(text):
        if token in seen_terms:
            continue
        seen_terms.add(token)
        if token in GENE_STOPLIST or token.upper() in allowed_terms:
            continue
        problems.append(
            f"Unsupported gene-like term in explanation: {token}."
        )

    normalized_text = _normalize_text(text)
    for phrase in BANNED_PHRASES:
        if phrase in normalized_text:
            problems.append(
                f"Banned phrase in explanation: {phrase}."
            )

    return ValidationResult(ok=not problems, problems=problems)


def _safe_fact_text(value: str | None, fallback: str) -> str:
    if value is None:
        return fallback
    stripped = humanize_text(str(value).strip())
    return stripped or fallback


def _with_period(text: str) -> str:
    stripped = text.strip()
    if not stripped:
        return ""
    if stripped[-1] in ".!?":
        return stripped
    return stripped + "."


def _finding_subject(fact: FactFinding) -> str:
    parts = [
        humanize_text(part)
        for part in (fact.gene, fact.condition)
        if part
    ]
    if len(parts) == 2:
        return f"{parts[0]} ({parts[1]})"
    if parts:
        return str(parts[0])
    return "This finding"


def _template_finding_paragraph(fact: FactFinding) -> str:
    subject = _finding_subject(fact)
    eligibility = fact.eligibility
    eligibility_display = humanize_token(eligibility)
    reason = _with_period(_safe_fact_text(fact.reason, ""))

    if eligibility == "eligible":
        sentences: list[str] = []
        inheritance = (
            f" under {humanize_text(fact.inheritance)} inheritance"
            if fact.inheritance
            else ""
        )
        sentences.append(
            f"{subject} was eligible for calculation{inheritance}."
        )
        sentences.append(
            "Parent 1 status: "
            f"{_safe_fact_text(fact.parent1_status, 'not reported')}; "
            "Parent 2 status: "
            f"{_safe_fact_text(fact.parent2_status, 'not reported')}."
        )
        if fact.classifications:
            sentences.append(
                "Reported classification: "
                + ", ".join(
                    humanize_token(classification)
                    for classification in fact.classifications
                )
                + "."
            )
        sentences.append(
            "Reported probabilities: affected "
            f"{format_probability(fact.affected_probability)}, carrier "
            f"{format_probability(fact.carrier_probability)}, unaffected "
            f"{format_probability(fact.unaffected_probability)}."
        )
        if reason:
            sentences.append(f"Recorded reason: {reason}")
        if fact.missing_evidence:
            missing = "; ".join(
                humanize_text(str(item).strip())
                for item in fact.missing_evidence
                if str(item).strip()
            )
            if missing:
                sentences.append(
                    _with_period(f"Missing evidence: {missing}")
                )
        return " ".join(sentences)

    if eligibility == "not_calculable":
        detail = reason or "no reason was recorded."
        return f"{subject} was not calculated: {detail}"

    detail = reason or "no reason was recorded."
    return (
        f"{subject} was not included in calculated results "
        f"({eligibility_display}): {detail}"
    )


def _is_uncertain_variant_fact(fact: FactFinding) -> bool:
    if fact.finding_type == "uncertain_variant":
        return True
    if str(fact.finding_id).startswith("uncertain_variant:"):
        return True
    return (
        fact.eligibility == "excluded"
        and str(fact.reason).strip().lower().startswith(
            "variant of uncertain significance"
        )
    )


def _template_uncertain_paragraph(
    fact: FactFinding,
    display_text: str | None = None,
    parents: Sequence[str] = (),
) -> str:
    subject = _finding_subject(fact)
    eligibility_display = humanize_token(fact.eligibility)
    reason = _with_period(_safe_fact_text(fact.reason, ""))
    detail = reason or "no reason was recorded."
    if not display_text:
        return (
            f"{subject} was not included in calculated results "
            f"({eligibility_display}): {detail}"
        )
    parent_note = (
        " (both parents)"
        if {"parent1", "parent2"} <= set(parents)
        else ""
    )
    return (
        f"{subject} variant {display_text}{parent_note} was not "
        f"included in calculated results ({eligibility_display}): "
        f"{detail}"
    )


def template_explanation(fact_sheet: FactSheet) -> str:
    """Build a deterministic plain-language explanation from facts only."""

    paragraphs: list[str] = []
    if not fact_sheet.findings:
        paragraphs.append(
            "No finding-level facts were reported in this assessment."
        )

    uncertain_groups: dict[tuple[str, str], dict[str, object]] = {}
    for fact in fact_sheet.findings:
        if not _is_uncertain_variant_fact(fact):
            continue
        for display in fact_sheet.uncertain_variant_displays.get(
            fact.finding_id,
            [],
        ):
            gene_key = str(fact.gene or "").strip().casefold()
            key = (gene_key, display.variant_key)
            group = uncertain_groups.get(key)
            if group is None:
                group = {
                    "fact": fact,
                    "display_text": humanize_text(
                        display.variant_display
                    ),
                    "parents": [],
                }
                uncertain_groups[key] = group
            parents = group["parents"]
            assert isinstance(parents, list)
            if display.parent not in parents:
                parents.append(display.parent)

    emitted_uncertain: set[tuple[str, str]] = set()
    for fact in fact_sheet.findings:
        if not _is_uncertain_variant_fact(fact):
            paragraph = _template_finding_paragraph(fact).strip()
            if paragraph:
                paragraphs.append(paragraph)
            continue
        displays = fact_sheet.uncertain_variant_displays.get(
            fact.finding_id,
            [],
        )
        if not displays:
            paragraph = _template_uncertain_paragraph(fact).strip()
            if paragraph:
                paragraphs.append(paragraph)
            continue
        for display in displays:
            gene_key = str(fact.gene or "").strip().casefold()
            key = (gene_key, display.variant_key)
            if key in emitted_uncertain:
                continue
            emitted_uncertain.add(key)
            group = uncertain_groups[key]
            grouped_fact = group["fact"]
            assert isinstance(grouped_fact, FactFinding)
            parents = group["parents"]
            assert isinstance(parents, list)
            display_text = str(group["display_text"])
            paragraph = _template_uncertain_paragraph(
                grouped_fact,
                display_text,
                parents,
            ).strip()
            if paragraph:
                paragraphs.append(paragraph)
    paragraphs.append(CLOSING_SENTENCE)
    return "\n\n".join(paragraphs)


def explain(
    response: OffspringRiskAssessmentResponse,
    provider: LlmProvider,
    enabled: bool,
) -> Explanation:
    """
    Produce a grounded explanation, falling back to a deterministic template.

    Provider error details and raw provider output are never included in
    fallback messages, and no fact sheet or explanation text is logged.
    """

    fact_sheet = build_fact_sheet(response)
    template_text = template_explanation(fact_sheet)
    template_result = validate_explanation(template_text, fact_sheet)

    if not enabled:
        return Explanation(
            text=template_text,
            method="template",
            validated=template_result.ok,
            problems=list(template_result.problems)
            + ["LLM explanation is disabled; deterministic template used."],
            provider_error=None,
        )

    try:
        system_prompt, user_prompt = build_prompts(fact_sheet)
        raw_text = provider.generate(system_prompt, user_prompt)
    except Exception:
        return Explanation(
            text=template_text,
            method="template",
            validated=template_result.ok,
            problems=list(template_result.problems),
            provider_error="LLM provider failed; deterministic template used.",
        )

    validation = validate_explanation(raw_text, fact_sheet)
    if validation.ok:
        return Explanation(
            text=raw_text,
            method="llm",
            validated=True,
            problems=[],
            provider_error=None,
        )

    return Explanation(
        text=template_text,
        method="template",
        validated=template_result.ok,
        problems=list(validation.problems)
        + ["LLM explanation failed validation; deterministic template used."],
        provider_error=None,
    )
