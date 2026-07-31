"""Journey state machine definition.

The journey is a deterministic finite state machine. Each state has:
- required data fields that must be present to enter
- allowed transitions to next states
- a human-readable label and description
"""

from __future__ import annotations

from enum import Enum
from typing import Callable

from pydantic import BaseModel, Field


class JourneyState(str, Enum):
    WELCOME = "welcome"
    ELIGIBILITY = "eligibility"
    DOCUMENTS = "documents"
    EXTRACTION = "extraction"
    REVIEW = "review"
    CLASSIFICATION = "classification"
    REGIME = "regime"
    FORM = "form"
    TAX = "tax"
    VALIDATION = "validation"
    SUMMARY = "summary"
    COMPLETE = "complete"


class StateTransition(BaseModel):
    """Defines an allowed transition between journey states."""

    from_state: JourneyState
    to_state: JourneyState
    required_fields: list[str] = Field(default_factory=list)
    description: str = ""


# State transition graph
# Each entry: (from_state, to_state, required_fields_in_context, description)
_TRANSITIONS_LIST = [
    (
        JourneyState.WELCOME,
        JourneyState.ELIGIBILITY,
        [],
        "User provides basic profile (PAN, name, DOB)",
    ),
    (
        JourneyState.ELIGIBILITY,
        JourneyState.DOCUMENTS,
        ["taxpayer"],
        "Check eligibility and collect documents",
    ),
    (
        JourneyState.DOCUMENTS,
        JourneyState.EXTRACTION,
        ["documents"],
        "Upload documents (Form 16, receipts, etc.)",
    ),
    (
        JourneyState.EXTRACTION,
        JourneyState.REVIEW,
        ["extracted_records"],
        "Extract structured data from documents",
    ),
    (
        JourneyState.REVIEW,
        JourneyState.CLASSIFICATION,
        ["confirmed_records"],
        "Review and correct extracted data",
    ),
    (
        JourneyState.CLASSIFICATION,
        JourneyState.REGIME,
        ["income", "deductions"],
        "Classify into income heads and deductions",
    ),
    (JourneyState.REGIME, JourneyState.FORM, ["regime_comparison"], "Compare old vs new regime"),
    (JourneyState.FORM, JourneyState.TAX, ["form_choice"], "Select appropriate ITR form"),
    (JourneyState.TAX, JourneyState.VALIDATION, ["tax_computation"], "Compute tax liability"),
    (JourneyState.VALIDATION, JourneyState.SUMMARY, ["validation_report"], "Validate completeness"),
    (JourneyState.SUMMARY, JourneyState.COMPLETE, ["summary"], "Generate filing-ready summary"),
]

# Allow going back one step for corrections
_BACK_TRACK: list[tuple[JourneyState, JourneyState, list[str], str]] = [
    (JourneyState.REVIEW, JourneyState.DOCUMENTS, [], "Go back to upload more documents"),
    (JourneyState.CLASSIFICATION, JourneyState.REVIEW, [], "Go back to review extracted data"),
    (JourneyState.REGIME, JourneyState.CLASSIFICATION, [], "Go back to review classification"),
    (JourneyState.FORM, JourneyState.REGIME, [], "Go back to compare regimes"),
    (JourneyState.TAX, JourneyState.FORM, [], "Go back to form selection"),
    (JourneyState.TAX, JourneyState.REGIME, [], "Go back to regime comparison"),
    (JourneyState.VALIDATION, JourneyState.TAX, [], "Go back to tax computation"),
    (JourneyState.SUMMARY, JourneyState.VALIDATION, [], "Go back to validation"),
]

ALL_TRANSITIONS: list[StateTransition] = []
for from_state, to_state, required_fields, description in _TRANSITIONS_LIST + _BACK_TRACK:
    ALL_TRANSITIONS.append(
        StateTransition(
            from_state=from_state,
            to_state=to_state,
            required_fields=required_fields,
            description=description,
        )
    )

# Quick lookup: from_state → list of possible to_states
TRANSITION_GRAPH: dict[JourneyState, list[JourneyState]] = {}
for t in ALL_TRANSITIONS:
    TRANSITION_GRAPH.setdefault(t.from_state, []).append(t.to_state)


def is_valid_transition(from_state: JourneyState, to_state: JourneyState) -> bool:
    """Check if a state transition is allowed."""
    return to_state in TRANSITION_GRAPH.get(from_state, [])


class JourneyStateInfo(BaseModel):
    """Metadata about a journey state for the UI."""

    state: JourneyState
    label: str
    description: str
    required_fields: list[str] = Field(default_factory=list)
    icon: str = ""


STATE_INFO: dict[JourneyState, JourneyStateInfo] = {
    JourneyState.WELCOME: JourneyStateInfo(
        state=JourneyState.WELCOME,
        label="Welcome",
        description="Welcome to the ITR filing assistant",
        icon="👋",
    ),
    JourneyState.ELIGIBILITY: JourneyStateInfo(
        state=JourneyState.ELIGIBILITY,
        label="Profile",
        description="Enter your PAN, name, date of birth, and filing status",
        icon="👤",
    ),
    JourneyState.DOCUMENTS: JourneyStateInfo(
        state=JourneyState.DOCUMENTS,
        label="Documents",
        description="Upload Form 16, rent receipts, bank statements, and other documents",
        icon="📎",
    ),
    JourneyState.EXTRACTION: JourneyStateInfo(
        state=JourneyState.EXTRACTION,
        label="Extraction",
        description="AI extracts structured data from your uploaded documents",
        icon="🤖",
    ),
    JourneyState.REVIEW: JourneyStateInfo(
        state=JourneyState.REVIEW,
        label="Review",
        description="Review and correct the extracted information",
        icon="🔍",
    ),
    JourneyState.CLASSIFICATION: JourneyStateInfo(
        state=JourneyState.CLASSIFICATION,
        label="Classification",
        description="Income and deductions are classified by head and section",
        icon="📊",
    ),
    JourneyState.REGIME: JourneyStateInfo(
        state=JourneyState.REGIME,
        label="Regime",
        description="Compare old vs new tax regime and choose the best one",
        icon="⚖️",
    ),
    JourneyState.FORM: JourneyStateInfo(
        state=JourneyState.FORM,
        label="ITR Form",
        description="We recommend the correct ITR form for your profile",
        icon="📋",
    ),
    JourneyState.TAX: JourneyStateInfo(
        state=JourneyState.TAX,
        label="Tax Computation",
        description="Tax liability is computed step by step",
        icon="🧮",
    ),
    JourneyState.VALIDATION: JourneyStateInfo(
        state=JourneyState.VALIDATION,
        label="Validation",
        description="Completeness check — are all documents and fields present?",
        icon="✅",
    ),
    JourneyState.SUMMARY: JourneyStateInfo(
        state=JourneyState.SUMMARY,
        label="Summary",
        description="Download your filing-ready summary with explanations",
        icon="📄",
    ),
    JourneyState.COMPLETE: JourneyStateInfo(
        state=JourneyState.COMPLETE,
        label="Complete",
        description="Your ITR preparation is complete. Download summary and file on the portal.",
        icon="🎉",
    ),
}


def get_state_label(state: JourneyState) -> str:
    return STATE_INFO.get(
        state, JourneyStateInfo(state=state, label=state.value, description="")
    ).label


def get_allowed_transitions(from_state: JourneyState) -> list[JourneyState]:
    """Return list of states that can be reached from the given state."""
    return TRANSITION_GRAPH.get(from_state, [])
