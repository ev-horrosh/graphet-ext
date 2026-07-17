from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from pydantic import BaseModel, Field

from graphet.register import register_model


@register_model
@dataclass
class AppInput:
    email_raw: str


@register_model
@dataclass
class AppState:
    # Raw input
    email_raw: str = ""

    # Extracted + classified
    email_extraction: "EmailExtraction" = field(default_factory=lambda: EmailExtraction())
    classification: "EmailClassification" = field(default_factory=lambda: EmailClassification())

    # Route decisions from classifier
    route_decisions: "RouteDecisions" = field(default_factory=lambda: RouteDecisions())

    # Optional knowledge enrichment and calculations
    knowledge_enrichment: "KnowledgeEnrichment" = field(default_factory=lambda: KnowledgeEnrichment())
    calculation_results: "CalculationResult" = field(default_factory=lambda: CalculationResult())

    # Draft + final
    draft_email: "DraftEmail" = field(default_factory=lambda: DraftEmail())
    final_email: "FinalEmail" = field(default_factory=lambda: FinalEmail())


@register_model
@dataclass
class AppResult:
    final_email: "FinalEmail"


# Domain / state models (dataclasses — serializable by asdict)


@register_model
@dataclass
class EmailExtraction:
    sender: str = ""
    subject: str = ""
    intent: str = ""
    extracted_details: str = ""


@register_model
@dataclass
class EmailClassification:
    category: str = ""
    needs_knowledge_loading: bool = False
    needs_calculation: bool = False
    needs_response_draft: bool = False
    confidence: float = 0.0


@register_model
@dataclass
class RouteDecisions:
    needs_knowledge_loading: bool = False
    needs_calculation: bool = False
    needs_response_draft: bool = False


@register_model
@dataclass
class KnowledgeEnrichment:
    needs_knowledge_loading: bool = False
    knowledge_snippets: str = ""


@register_model
@dataclass
class CalculationResult:
    needs_calculation: bool = False
    calculation_summary: str = ""
    variables: dict[str, Any] = field(default_factory=dict)


@register_model
@dataclass
class DraftEmail:
    to: str = ""
    subject: str = ""
    body: str = ""
    notes: str = ""


@register_model
@dataclass
class FinalEmail:
    to: str = ""
    subject: str = ""
    body: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


# Agent composite output wrappers (Pydantic — wraps dataclass types)


class EmailClassifierOut(BaseModel):
    classification: EmailClassification = Field(default_factory=EmailClassification)
    route_decisions: RouteDecisions = Field(default_factory=RouteDecisions)


class KnowledgeEnricherOut(BaseModel):
    knowledge_enrichment: KnowledgeEnrichment = Field(default_factory=KnowledgeEnrichment)


class EmailCalculatorOut(BaseModel):
    calculation_results: CalculationResult = Field(default_factory=CalculationResult)


class ResponseDrafterOut(BaseModel):
    draft_email: DraftEmail = Field(default_factory=DraftEmail)


class ResponseFinalizerOut(BaseModel):
    final_email: FinalEmail = Field(default_factory=FinalEmail)
