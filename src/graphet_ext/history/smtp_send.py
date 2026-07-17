"""SMTP SendPort using stdlib smtplib (no extra deps)."""

from __future__ import annotations

import os
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Any, Mapping


@dataclass
class SmtpSendPort:
    """Send email via SMTP (STARTTLS by default).

    Configure via constructor or env::

        SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM, SMTP_TLS
    """

    host: str
    port: int = 587
    username: str | None = None
    password: str | None = None
    from_addr: str | None = None
    use_tls: bool = True
    timeout: float = 30.0

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> SmtpSendPort:
        e = env if env is not None else os.environ
        host = (e.get("SMTP_HOST") or "").strip()
        if not host:
            raise ValueError("SMTP_HOST is required")
        port = int(e.get("SMTP_PORT") or "587")
        tls_raw = (e.get("SMTP_TLS") or "1").strip().lower()
        use_tls = tls_raw not in ("0", "false", "no")
        return cls(
            host=host,
            port=port,
            username=(e.get("SMTP_USER") or None),
            password=(e.get("SMTP_PASSWORD") or None),
            from_addr=(e.get("SMTP_FROM") or e.get("SMTP_USER") or None),
            use_tls=use_tls,
        )

    async def send(
        self,
        *,
        to: str,
        subject: str = "",
        body: str = "",
        meta: dict[str, Any] | None = None,
    ) -> str:
        # smtplib is blocking; fine for SMB volume
        return self.send_sync(to=to, subject=subject, body=body, meta=meta)

    def send_sync(
        self,
        *,
        to: str,
        subject: str = "",
        body: str = "",
        meta: dict[str, Any] | None = None,
    ) -> str:
        from_addr = self.from_addr or self.username
        if not from_addr:
            raise ValueError("from_addr / SMTP_FROM required")

        msg = EmailMessage()
        msg["From"] = from_addr
        msg["To"] = to
        msg["Subject"] = subject or "(no subject)"
        msg.set_content(body or "")

        if meta and meta.get("reply_to"):
            msg["Reply-To"] = str(meta["reply_to"])

        with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
            smtp.ehlo()
            if self.use_tls:
                smtp.starttls()
                smtp.ehlo()
            if self.username and self.password:
                smtp.login(self.username, self.password)
            refused = smtp.send_message(msg)

        # empty refused dict means all accepted
        receipt = f"smtp:{to}:{subject[:40]}"
        if refused:
            raise RuntimeError(f"SMTP refused: {refused}")
        return receipt
