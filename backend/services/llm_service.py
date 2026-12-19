import logging
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Optional, Sequence

from .context_tree_service import merge_node_outputs
from .llm_config import LLMConfig, load_config
from .openrouter_client import complete
from .prompt_service import (
    build_analysis_prompt,
    build_anatomy_prompt,
    build_verdict_prompt,
    parse_json_response,
)
from .rag_service import build_claim_rag_context
from .search_service import fetch_claim_search_context

logger = logging.getLogger(__name__)

ALLOWED_VERDICTS = ("True", "False", "Misleading", "Unverified", "Likely True", "Likely False")
DEFAULT_CONFIDENCE = 35

FACTS_LIST_FIELDS = ("key_points", "supporting_evidence", "contradictions", "open_questions")
SOURCES_LIST_FIELDS = ("trusted_sources", "weak_sources", "coverage_gaps")
LOGIC_LIST_FIELDS = ("strengths", "weaknesses", "assumptions", "fallacies")
ANATOMY_LIST_FIELDS = (
    "why_people_believe_it",
    "spread_factors",
    "emotional_drivers",
    "cognitive_biases",
    "resilience_factors",
)

EMPTY_RESULT = "none"


def _default_facts_node() -> Dict[str, Any]:
    return {
        "summary": "No reliable prior-chat facts were retrieved; using fallback analysis.",
        "key_points": [],
        "supporting_evidence": [],
        "contradictions": [],
        "open_questions": [],
    }


def _default_sources_node() -> Dict[str, Any]:
    return {
        "summary": "Live source search was unavailable or inconclusive.",
        "trusted_sources": [],
        "weak_sources": [],
        "coverage_gaps": [],
        "source_quality": "Unknown",
    }


def _default_logic_node() -> Dict[str, Any]:
    return {
        "summary": "Logic review fallback: insufficient structured evidence for a deeper logic critique.",
        "strengths": [],
        "weaknesses": [],
        "assumptions": [],
        "fallacies": [],
        "consistency_check": "Evidence review was incomplete, so logical consistency remains uncertain.",
    }


def _default_anatomy_node() -> Dict[str, Any]:
    return {
        "summary": "Belief-anatomy fallback: people may accept the claim due to uncertainty, repetition, or partial evidence.",
        "why_people_believe_it": [],
        "spread_factors": [],
        "emotional_drivers": [],
        "cognitive_biases": [],
        "resilience_factors": [],
    }


def _default_verdict(claim: str, model: str) -> Dict[str, Any]:
    return {
        "verdict": "Unverified",
        "confidence_score": DEFAULT_CONFIDENCE,
        "facts": _default_facts_node(),
        "sources": _default_sources_node(),
        "logic_analysis": _default_logic_node(),
        "anatomy_of_belief": _default_anatomy_node(),
        "context_tree": {
            "why_it_may_be_true": [],
            "why_it_may_be_false": [],
        },
        "meta": {
            "model": model,
            "rag_used": False,
            "search_used": False,
        },
    }


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def _as_string_list(value: Any) -> List[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    return [text for text in (_as_text(item) for item in value) if text]


def _coerce_node(
    raw: Any,
    defaults: Dict[str, Any],
    list_fields: Sequence[str],
    text_defaults: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Coerce one model-produced section into the exact shape the merge layer expects."""
    source = raw if isinstance(raw, dict) else {}
    node: Dict[str, Any] = {"summary": _as_text(source.get("summary")) or defaults["summary"]}
    for field in list_fields:
        node[field] = _as_string_list(source.get(field))
    for field, default_value in (text_defaults or {}).items():
        node[field] = _as_text(source.get(field)) or default_value
    return node


def _normalize_confidence(value: Any) -> int:
    if isinstance(value, float) and value <= 1:
        return max(0, min(100, int(value * 100)))
    if isinstance(value, int):
        return max(0, min(100, value))
    try:
        parsed = float(value)
        if parsed <= 1:
            parsed *= 100
        return max(0, min(100, int(parsed)))
    except Exception:
        return 0


def _normalize_verdict(value: Any) -> str:
    text = _as_text(value).lower()
    for allowed in ALLOWED_VERDICTS:
        if text == allowed.lower():
            return allowed
    return "Unverified"


def _invoke_json_prompt(
    prompt_text: str,
    fallback: Dict[str, Any],
    node_name: str,
    config: LLMConfig,
) -> Dict[str, Any]:
    """Run one OpenRouter call and parse its JSON answer, recording failures instead of raising."""
    try:
        content = complete(prompt_text, config)
        return parse_json_response(content, fallback)
    except Exception as exc:
        logger.exception("LLM invocation failed for %s", node_name)
        failed = dict(fallback)
        failed["_error"] = f"{node_name} failed: {exc.__class__.__name__}: {str(exc).strip() or 'unknown error'}"
        return failed


def _format_items(items: Sequence[str]) -> str:
    return "; ".join(items) if items else EMPTY_RESULT


def _build_evidence_digest(
    facts_node: Dict[str, Any],
    sources_node: Dict[str, Any],
    logic_node: Dict[str, Any],
    anatomy_node: Optional[Dict[str, Any]] = None,
) -> str:
    """Substantive findings only - no raw search dumps or retrieval payloads."""
    lines = [
        "FACTS",
        f"- summary: {facts_node.get('summary', '')}",
        f"- key points: {_format_items(facts_node.get('key_points', []))}",
        f"- supporting evidence: {_format_items(facts_node.get('supporting_evidence', []))}",
        f"- contradictions: {_format_items(facts_node.get('contradictions', []))}",
        f"- open questions: {_format_items(facts_node.get('open_questions', []))}",
        "SOURCES",
        f"- summary: {sources_node.get('summary', '')}",
        f"- source quality: {sources_node.get('source_quality', 'Unknown')}",
        f"- trusted sources: {_format_items(sources_node.get('trusted_sources', []))}",
        f"- weak sources: {_format_items(sources_node.get('weak_sources', []))}",
        f"- coverage gaps: {_format_items(sources_node.get('coverage_gaps', []))}",
        "LOGIC",
        f"- summary: {logic_node.get('summary', '')}",
        f"- strengths: {_format_items(logic_node.get('strengths', []))}",
        f"- weaknesses: {_format_items(logic_node.get('weaknesses', []))}",
        f"- assumptions: {_format_items(logic_node.get('assumptions', []))}",
        f"- fallacies: {_format_items(logic_node.get('fallacies', []))}",
        f"- consistency check: {logic_node.get('consistency_check', '')}",
    ]
    if anatomy_node is not None:
        lines.extend(
            [
                "BELIEF DYNAMICS",
                f"- summary: {anatomy_node.get('summary', '')}",
                f"- why people believe it: {_format_items(anatomy_node.get('why_people_believe_it', []))}",
                f"- spread factors: {_format_items(anatomy_node.get('spread_factors', []))}",
                f"- emotional drivers: {_format_items(anatomy_node.get('emotional_drivers', []))}",
                f"- cognitive biases: {_format_items(anatomy_node.get('cognitive_biases', []))}",
                f"- resilience factors: {_format_items(anatomy_node.get('resilience_factors', []))}",
            ]
        )
    return "\n".join(lines)


@dataclass
class AnalysisSections:
    """Facts, sources, and logic produced by the single combined analysis call."""

    facts: Dict[str, Any]
    sources: Dict[str, Any]
    logic: Dict[str, Any]
    error: str = ""
    failed: bool = False


def _run_analysis_node(
    claim: str,
    rag_context: Dict[str, Any],
    search_context: Dict[str, Any],
    config: LLMConfig,
) -> AnalysisSections:
    prompt_text = build_analysis_prompt(
        claim,
        rag_context.get("retrieval_summary", ""),
        search_context.get("summarized_results", ""),
    )
    raw = _invoke_json_prompt(prompt_text, {}, "analysis_node", config)
    failed = bool(raw.get("_error"))

    facts = _coerce_node(raw.get("facts"), _default_facts_node(), FACTS_LIST_FIELDS)
    sources = _coerce_node(
        raw.get("sources"),
        _default_sources_node(),
        SOURCES_LIST_FIELDS,
        {"source_quality": "Unknown"},
    )
    logic = _coerce_node(
        raw.get("logic_analysis"),
        _default_logic_node(),
        LOGIC_LIST_FIELDS,
        {"consistency_check": _default_logic_node()["consistency_check"]},
    )

    errors: List[str] = []
    if failed:
        errors.append(str(raw["_error"]))
    else:
        missing = [
            name for name in ("facts", "sources", "logic_analysis") if not isinstance(raw.get(name), dict)
        ]
        if missing:
            errors.append(f"analysis_node missing sections: {', '.join(missing)}")

    return AnalysisSections(facts=facts, sources=sources, logic=logic, error="; ".join(errors), failed=failed)


def _run_anatomy_node(claim: str, digest: str, config: LLMConfig) -> tuple[Dict[str, Any], str]:
    prompt_text = build_anatomy_prompt(claim, digest)
    raw = _invoke_json_prompt(prompt_text, _default_anatomy_node(), "anatomy_node", config)
    node = _coerce_node(raw, _default_anatomy_node(), ANATOMY_LIST_FIELDS)
    return node, str(raw.get("_error", ""))


def _run_verdict_node(claim: str, digest: str, config: LLMConfig) -> tuple[Dict[str, Any], str]:
    fallback = {
        "verdict": "Unverified",
        "confidence_score": DEFAULT_CONFIDENCE,
        "summary": "Fallback verdict due to model or parsing issues.",
        "key_considerations": [],
    }
    prompt_text = build_verdict_prompt(claim, digest)
    raw = _invoke_json_prompt(prompt_text, fallback, "verdict_node", config)
    verdict_node = {
        "verdict": _normalize_verdict(raw.get("verdict")),
        "confidence_score": _normalize_confidence(raw.get("confidence_score", DEFAULT_CONFIDENCE)),
        "summary": _as_text(raw.get("summary")) or fallback["summary"],
        "key_considerations": _as_string_list(raw.get("key_considerations")),
    }
    return verdict_node, str(raw.get("_error", ""))


def _apply_meta(
    report: Dict[str, Any],
    config: LLMConfig,
    rag_context: Dict[str, Any],
    search_context: Dict[str, Any],
    diagnostics: Sequence[str],
) -> Dict[str, Any]:
    meta = report.setdefault("meta", {})
    meta["model"] = config.model
    meta["rag_used"] = bool(rag_context.get("retrieval_count", 0))
    meta["search_used"] = bool(search_context.get("search_available", False))
    meta.setdefault("retrieval_count", rag_context.get("retrieval_count", 0))
    meta.setdefault("retrieval_strategy", rag_context.get("retrieval_strategy", "unknown"))
    meta.setdefault("search_provider", search_context.get("search_provider", "unknown"))

    entries = [entry for entry in diagnostics if entry]
    if search_context.get("error"):
        entries.append(str(search_context["error"]))
    meta["diagnostics"] = entries
    meta["partial_failure"] = bool(entries)
    return meta


STAGE_ANALYSIS = "analysis"
STAGE_ANATOMY = "anatomy"
STAGE_VERDICT = "verdict"
STAGE_DONE = "done"


def new_state(claim: str) -> Dict[str, Any]:
    """Create a JSON-serializable pipeline state: one model call per stage."""
    config = load_config()
    state: Dict[str, Any] = {
        "claim": claim,
        "stage": STAGE_ANALYSIS if claim and claim.strip() else STAGE_DONE,
        "model": config.model,
        "failed": False,
        "facts": {},
        "sources": {},
        "logic": {},
        "anatomy": {},
        "verdict": {},
        "rag": {"retrieval_count": 0, "retrieval_strategy": "none"},
        "search": {"search_available": False, "search_provider": "unknown", "error": ""},
        "diagnostics": [],
        "report": None,
    }
    if state["stage"] == STAGE_DONE:
        state["report"] = _default_verdict(claim or "", config.model)
    return state


def _config_for_state(state: Dict[str, Any]) -> LLMConfig:
    """Keep the model pinned at the value the job started with."""
    config = load_config()
    model = state.get("model")
    if model and model != config.model:
        config = replace(config, model=model)
    return config


def _run_analysis_stage(
    state: Dict[str, Any],
    config: LLMConfig,
    db=None,
    user_id: int | None = None,
) -> Dict[str, Any]:
    claim = state["claim"]
    rag_context: Dict[str, Any] = {
        "retrieved_items": [],
        "retrieval_summary": "",
        "retrieval_count": 0,
        "retrieval_strategy": "none",
    }
    search_context: Dict[str, Any] = {
        "raw_results": "",
        "summarized_results": "",
        "search_available": False,
        "search_provider": "unknown",
        "error": "",
    }

    try:
        rag_context = build_claim_rag_context(claim, db, user_id=user_id)
        search_context = fetch_claim_search_context(claim)
    except Exception as exc:
        logger.exception("Context gathering failed")
        state["diagnostics"].append(
            f"context_failed: {exc.__class__.__name__}: {str(exc).strip() or 'unknown error'}"
        )

    state["rag"] = {
        "retrieval_count": rag_context.get("retrieval_count", 0),
        "retrieval_strategy": rag_context.get("retrieval_strategy", "none"),
    }
    state["search"] = {
        "search_available": search_context.get("search_available", False),
        "search_provider": search_context.get("search_provider", "unknown"),
        "error": search_context.get("error", ""),
    }

    sections = _run_analysis_node(claim, rag_context, search_context, config)
    if sections.error:
        state["diagnostics"].append(sections.error)

    if sections.failed:
        # The endpoint (key, quota, network) is unhealthy: do not burn two more calls.
        state["failed"] = True
        state["stage"] = STAGE_DONE
        fallback = _default_verdict(claim, config.model)
        _apply_meta(fallback, config, state["rag"], state["search"], state["diagnostics"])
        state["report"] = fallback
        return state

    state["facts"] = sections.facts
    state["sources"] = sections.sources
    state["logic"] = sections.logic
    state["stage"] = STAGE_ANATOMY
    return state


def _build_report(state: Dict[str, Any], config: LLMConfig) -> Dict[str, Any]:
    merged = merge_node_outputs(
        claim=state["claim"],
        facts_node=state["facts"],
        sources_node=state["sources"],
        logic_node=state["logic"],
        anatomy_node=state["anatomy"],
        rag_meta=state["rag"],
        search_meta=state["search"],
        model_name=config.model,
    )
    verdict_node = state.get("verdict") or {}
    merged["verdict"] = verdict_node.get("verdict", merged.get("verdict", "Unverified"))
    merged["confidence_score"] = verdict_node.get("confidence_score", merged.get("confidence_score", 0))
    merged["verdict_rationale"] = verdict_node.get("summary", "")
    merged["verdict_considerations"] = verdict_node.get("key_considerations", [])
    _apply_meta(merged, config, state["rag"], state["search"], state["diagnostics"])
    return merged


def run_stage(state: Dict[str, Any], db=None, user_id: int | None = None) -> Dict[str, Any]:
    """Run the next pipeline stage (at most one model call) and return the state."""
    stage = state.get("stage", STAGE_DONE)
    if stage == STAGE_DONE:
        return state

    config = _config_for_state(state)
    claim = state.get("claim", "")

    try:
        if stage == STAGE_ANALYSIS:
            return _run_analysis_stage(state, config, db=db, user_id=user_id)

        if stage == STAGE_ANATOMY:
            digest = _build_evidence_digest(state["facts"], state["sources"], state["logic"])
            anatomy_node, anatomy_error = _run_anatomy_node(claim, digest, config)
            if anatomy_error:
                state["diagnostics"].append(anatomy_error)
            state["anatomy"] = anatomy_node
            state["stage"] = STAGE_VERDICT
            return state

        if stage == STAGE_VERDICT:
            digest = _build_evidence_digest(state["facts"], state["sources"], state["logic"], state["anatomy"])
            verdict_node, verdict_error = _run_verdict_node(claim, digest, config)
            if verdict_error:
                state["diagnostics"].append(verdict_error)
            state["verdict"] = verdict_node
            state["report"] = _build_report(state, config)
            state["stage"] = STAGE_DONE
            return state
    except Exception as exc:
        logger.exception("Pipeline stage %s failed", stage)
        state["failed"] = True
        state["stage"] = STAGE_DONE
        state["diagnostics"].append(
            f"stage_failed: {stage}: {exc.__class__.__name__}: {str(exc).strip() or 'unknown error'}"
        )
        fallback = _default_verdict(claim, config.model)
        _apply_meta(fallback, config, state["rag"], state["search"], state["diagnostics"])
        state["report"] = fallback
        return state

    state["stage"] = STAGE_DONE
    state["diagnostics"].append(f"unknown stage: {stage}")
    state["report"] = state.get("report") or _default_verdict(claim, config.model)
    return state


def analyze_claim_with_context_tree(claim: str, db=None, user_id: int | None = None) -> dict:
    """Run the whole pipeline in one call (single-request path for local/Docker use)."""
    state = new_state(claim)
    while state.get("stage") != STAGE_DONE:
        state = run_stage(state, db=db, user_id=user_id)
    return state["report"] or _default_verdict(claim, load_config().model)
