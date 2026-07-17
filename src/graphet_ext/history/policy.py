"""Outbound send policy guards before calling a SendPort."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from graphet_ext.history.send import SendPort
from graphet_ext.history.sqlite import SqliteHistoryStore


@dataclass
class SendPolicy:
    """Rules evaluated before an outbound send."""

    max_auto_amount: float | None = None
    quiet_hours: tuple[int, int] | None = None  # (start_hour, end_hour) local, may wrap midnight
    require_human_if_risk: bool = True
    blocked_domains: set[str] = field(default_factory=set)
    dry_run: bool = False
    timezone: str = "UTC"


@dataclass
class PolicyDecision:
    allowed: bool
    reason: str
    require_human: bool = False


def evaluate_send_policy(
    policy: SendPolicy,
    *,
    to: str,
    subject: str = "",
    body: str = "",
    meta: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> PolicyDecision:
    """Return allow / deny / require_human for an outbound message."""
    meta = dict(meta or {})
    to_l = (to or "").strip().lower()

    if policy.dry_run:
        return PolicyDecision(allowed=False, reason="dry_run", require_human=False)

    if "@" in to_l:
        domain = to_l.rsplit("@", 1)[-1]
        blocked = {d.lower().lstrip("@") for d in policy.blocked_domains}
        if domain in blocked:
            return PolicyDecision(allowed=False, reason=f"blocked_domain:{domain}")

    if policy.quiet_hours is not None:
        start_h, end_h = policy.quiet_hours
        try:
            tz = ZoneInfo(policy.timezone)
        except Exception:
            tz = ZoneInfo("UTC")
        local = (now or datetime.now(tz=tz)).astimezone(tz)
        hour = local.hour
        in_quiet = (
            start_h <= hour < end_h
            if start_h < end_h
            else hour >= start_h or hour < end_h
        )
        if in_quiet:
            return PolicyDecision(
                allowed=False,
                reason=f"quiet_hours:{start_h}-{end_h}",
                require_human=True,
            )

    amount = meta.get("amount")
    if policy.max_auto_amount is not None and amount is not None:
        try:
            amt = float(amount)
        except (TypeError, ValueError):
            amt = None
        if amt is not None and amt > policy.max_auto_amount:
            return PolicyDecision(
                allowed=False,
                reason=f"amount:{amt}>max_auto:{policy.max_auto_amount}",
                require_human=True,
            )

    risk = str(meta.get("risk") or "normal").lower()
    if policy.require_human_if_risk and risk in ("high", "critical"):
        return PolicyDecision(
            allowed=False,
            reason=f"risk:{risk}",
            require_human=True,
        )

    _ = subject, body  # reserved for future content rules
    return PolicyDecision(allowed=True, reason="ok")


@dataclass
class PolicySendPort:
    """Evaluate :class:`SendPolicy` then delegate to an inner :class:`SendPort`."""

    inner: SendPort
    policy: SendPolicy
    store: SqliteHistoryStore | None = None

    async def send(
        self,
        *,
        to: str,
        subject: str = "",
        body: str = "",
        meta: dict[str, Any] | None = None,
    ) -> str:
        meta = dict(meta or {})
        decision = evaluate_send_policy(
            self.policy, to=to, subject=subject, body=body, meta=meta
        )
        if decision.allowed and not decision.require_human:
            return await self.inner.send(to=to, subject=subject, body=body, meta=meta)

        # Blocked or needs human — update existing interaction if possible
        receipt = f"policy:{decision.reason}"
        iid = meta.get("interaction_id")
        if self.store is not None and iid is not None:
            status = "waiting_approval" if decision.require_human else "ignored"
            fields: dict[str, Any] = {
                "status": status,
                "draft_reply": body or None,
                "subject": subject or None,
            }
            if meta.get("run_id"):
                fields["run_id"] = meta["run_id"]
            try:
                self.store.update_interaction(int(iid), **fields)
            except Exception:
                pass
        return receipt
