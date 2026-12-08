import html
import logging
from urllib.parse import quote

import httpx

from src.core.config import settings

logger = logging.getLogger(__name__)

RESEND_API_URL = "https://api.resend.com/emails"


class EmailService:
    """Transactional email dispatcher using the Resend HTTP API with safe dev-mode fallback."""

    async def send_email(self, to_email: str, subject: str, html_body: str) -> bool:
        if not settings.RESEND_API_KEY:
            logger.info("RESEND_API_KEY not configured; simulated email dispatch (subject='%s')", subject)
            return False

        payload = {
            "from": settings.EMAIL_FROM,
            "to": [to_email],
            "subject": subject,
            "html": html_body,
        }
        headers = {
            "Authorization": f"Bearer {settings.RESEND_API_KEY}",
            "Content-Type": "application/json",
        }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(RESEND_API_URL, json=payload, headers=headers)
                resp.raise_for_status()
            return True
        except httpx.HTTPError:
            logger.exception("Failed to send transactional email via Resend (subject='%s')", subject)
            return False

    async def send_verification_otp(self, to_email: str, otp_code: str) -> bool:
        safe_code = html.escape(otp_code, quote=True)
        body = (
            "<div style='font-family:sans-serif;max-width:480px;margin:0 auto;'>"
            "<h2>Verify your email</h2>"
            "<p>Enter the following 6-digit verification code to activate your Raygust account:</p>"
            f"<p style='font-size:28px;font-weight:bold;letter-spacing:4px;'>{safe_code}</p>"
            "<p>This code expires in 10 minutes.</p>"
            "</div>"
        )
        return await self.send_email(to_email, "Your Raygust verification code", body)

    async def send_password_reset(self, to_email: str, raw_token: str) -> bool:
        base_url = settings.FRONTEND_URL.rstrip("/")
        reset_url = f"{base_url}/reset-password?token={quote(raw_token, safe='')}"
        safe_url = html.escape(reset_url, quote=True)
        body = (
            "<div style='font-family:sans-serif;max-width:480px;margin:0 auto;'>"
            "<h2>Reset your password</h2>"
            "<p>Click the button below to choose a new password. This link expires in 15 minutes.</p>"
            f'<p><a href="{safe_url}" style=\'display:inline-block;padding:10px 18px;'
            "background:#18181b;color:#ffffff;text-decoration:none;border-radius:8px;'>"
            "Reset Password</a></p>"
            "<p>If you did not request a password reset, you can safely ignore this email.</p>"
            "</div>"
        )
        return await self.send_email(to_email, "Reset your Raygust password", body)

    async def send_workspace_invite(
        self,
        to_email: str,
        inviter_name: str,
        workspace_name: str,
        invite_token: str,
    ) -> bool:
        base_url = settings.FRONTEND_URL.rstrip("/")
        accept_url = f"{base_url}/signup?invite={quote(invite_token, safe='')}"
        safe_url = html.escape(accept_url, quote=True)
        safe_inviter = html.escape(inviter_name, quote=True)
        safe_workspace = html.escape(workspace_name, quote=True)
        body = (
            "<div style='font-family:sans-serif;max-width:480px;margin:0 auto;'>"
            f"<h2>You've been invited to {safe_workspace}</h2>"
            f"<p><strong>{safe_inviter}</strong> invited you to collaborate on Raygust.</p>"
            f'<p><a href="{safe_url}" style=\'display:inline-block;padding:10px 18px;'
            "background:#18181b;color:#ffffff;text-decoration:none;border-radius:8px;'>"
            "Accept Invitation</a></p>"
            "</div>"
        )
        return await self.send_email(to_email, f"Invitation to join {workspace_name} on Raygust", body)


email_service = EmailService()
