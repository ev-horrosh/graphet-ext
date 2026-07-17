"""Models for chat_kb — KB-grounded chat with code-execution math."""

from __future__ import annotations

from dataclasses import dataclass, field

from graphet.register import register_model
from pydantic import BaseModel, Field


@register_model
@dataclass
class ChatInput:
    """One user turn (+ optional session history packed by the server)."""

    text: str = ""
    session_id: str = ""
    history_blurb: str = ""  # prior turns, already truncated by the server


@register_model
@dataclass
class ChatState:
    text: str = ""
    session_id: str = ""
    history_blurb: str = ""
    kb_query: str = ""
    kb_context: str = ""
    # Filled by chat_calculate (CodeExecutionTool)
    calculation_results: str = ""
    used_calculation: bool = False
    calculation_notes: str = ""
    # Filled by chat_reply
    reply: str = ""
    used_knowledge: bool = False


@register_model
@dataclass
class ChatResult:
    result: str = ""
    session_id: str = ""
    used_knowledge: bool = False
    used_calculation: bool = False
    calculation_notes: str = ""


class ChatCalculateOut(BaseModel):
    """Optional arithmetic via code execution (same idea as email_edge calculator)."""

    needs_calculation: bool = Field(
        default=False,
        description="True if the user asked for a count, sum, total, tax, discount, or qty×rate",
    )
    calculation_results: str = Field(
        default="",
        description=(
            "Human-readable results after running code execution "
            "(e.g. '3 hours × $95/hr = $285'). Empty if no math needed."
        ),
    )
    calculation_notes: str = Field(
        default="",
        description="Short formula trace (e.g. '3 * 95 = 285'); empty if none",
    )
    used_calculation: bool = Field(
        default=False,
        description="True only if the code execution tool was actually run",
    )


class ChatReplyOut(BaseModel):
    reply: str = Field(
        default="",
        description="Customer-facing chat reply (1–4 short paragraphs)",
    )
    used_knowledge: bool = Field(
        default=False,
        description="True if the reply relied on knowledge snippets",
    )
