from __future__ import annotations

from functools import lru_cache

from pydantic_ai import Agent
from pydantic_ai.capabilities import NativeTool
from pydantic_ai.native_tools import CodeExecutionTool

from .models import (
    EmailExtraction,
    EmailClassifierOut,
    KnowledgeEnricherOut,
    KnowledgeEnrichment,
    EmailCalculatorOut,
    CalculationResult,
    ResponseDrafterOut,
    DraftEmail,
    ResponseFinalizerOut,
    FinalEmail,
)

# Default model name in comments: openai:gpt-5.4-nano
EXTRACT_INSTRUCTIONS = (
    "You extract structured data from an incoming email.\n\n"
    "Read the raw email text provided by the user.\n\n"
    "Produce an EmailExtraction object capturing key fields needed downstream (sender,\n"
    "subject, and intent-bearing details).\n\n"
    "Preserve the original raw email text.\n\n"
)

CLASSIFY_INSTRUCTIONS = (
    "Classify the email's intent and determine which downstream steps are needed.\n\n"
    "Output an EmailClassification plus a route_decisions object with boolean flags:\n\n"
    "- needs_knowledge_loading: TRUE when the customer asks about product prices, availability, inventory, specifications, variants, or SKUs. Also true for any question that requires looking up product catalog data.\n"
    "- needs_calculation: TRUE when the customer asks for totals, discounts, tax, shipping costs, or bulk pricing calculations.\n"
    "- needs_response_draft: TRUE when a customer-facing reply is needed (almost always true unless it's purely internal routing).\n\n"
    "Be conservative: if unsure about knowledge or calculation needs, set them to TRUE. The knowledge_enricher and calculator can return empty results if not applicable.\n\n"
    "Always set needs_response_draft=\"yes\" for customer inquiries."
)

KNOWLEDGE_ENRICH_INSTRUCTIONS = (
    "Optionally enrich the email with knowledge needed to craft a response.\n\n"
    "Use classification and extracted email details.\n\n"
    "If needs_knowledge_loading is false, return a KnowledgeEnrichment indicating\n"
    "no additional knowledge (but keep the shape valid).\n\n"
    "You have access to TWO knowledge bases:\n"
    "The knowledge_enricher step will have already populated knowledge_snippets.\n"
    "Include those snippets in your KnowledgeEnrichment output."
)

CALCULATE_INSTRUCTIONS = (
    "Optionally perform any required calculations to support the response.\n\n"
    "Use classification, email_extraction, and knowledge_enrichment.\n\n"
    "If needs_calculation is false, return a CalculationResult that indicates no\n"
    "calculations were performed (but keep the shape valid).\n\n"
)

DRAFT_INSTRUCTIONS = (
    "Draft a response email based on extracted email info, classification,\n"
    "knowledge enrichment, and calculation results.\n\n"
    "If drafting is not needed (route_decisions.needs_response_draft is false),\n"
    "produce a minimal safe acknowledgement or no-op draft while keeping DraftEmail\n"
    "shape valid.\n\n"
    "Include actual prices, availability, and product details from knowledge_enrichment\n"
    "when answering customer questions. Do not draft an inquiry to a supplier —\n"
    "answer the customer directly with the information you have."
)

FINALIZE_INSTRUCTIONS = (
    "Finalize the drafted response into a final email.\n\n"
    "Ensure the message is coherent and references key extracted fields when appropriate.\n\n"
)


@lru_cache(maxsize=8)
def email_extractor_agent(model: str) -> Agent[None, EmailExtraction]:
    return Agent(model, output_type=EmailExtraction, system_prompt=EXTRACT_INSTRUCTIONS)


@lru_cache(maxsize=8)
def email_classifier_agent(model: str) -> Agent[None, EmailClassifierOut]:
    return Agent(model, output_type=EmailClassifierOut, system_prompt=CLASSIFY_INSTRUCTIONS)


@lru_cache(maxsize=8)
def knowledge_enricher_agent(model: str) -> Agent[None, KnowledgeEnricherOut]:
    """Agent that returns knowledge_enrichment populated by the step function.

    The actual retrieval is done in the knowledge_enricher step function
    using KnowledgeAgent directly.
    """
    return Agent(model, output_type=KnowledgeEnricherOut, system_prompt=KNOWLEDGE_ENRICH_INSTRUCTIONS)


@lru_cache(maxsize=8)
def calculate_agent(model: str) -> Agent[None, EmailCalculatorOut]:
    return Agent(
        model,
        output_type=EmailCalculatorOut,
        system_prompt=CALCULATE_INSTRUCTIONS,
        capabilities=[NativeTool(CodeExecutionTool())],
    )


@lru_cache(maxsize=8)
def response_drafter_agent(model: str) -> Agent[None, ResponseDrafterOut]:
    return Agent(model, output_type=ResponseDrafterOut, system_prompt=DRAFT_INSTRUCTIONS)


@lru_cache(maxsize=8)
def response_finalizer_agent(model: str) -> Agent[None, ResponseFinalizerOut]:
    return Agent(model, output_type=ResponseFinalizerOut, system_prompt=FINALIZE_INSTRUCTIONS)