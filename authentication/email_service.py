import smtplib
from email.message import EmailMessage


class EmailDeliveryError(Exception):
    pass


def send_email(config, recipient, subject, html_body):
    if not config.get("SMTP_EMAIL") or not config.get("SMTP_PASSWORD"):
        raise EmailDeliveryError("Email delivery is not configured.")

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = f"MindCare AI <{config['SMTP_EMAIL']}>"
    message["To"] = recipient
    message.set_content("This email contains information that requires an HTML-capable email client.")
    message.add_alternative(html_body, subtype="html")

    try:
        with smtplib.SMTP(config["SMTP_SERVER"], config["SMTP_PORT"], timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(config["SMTP_EMAIL"], config["SMTP_PASSWORD"])
            server.send_message(message)
    except (smtplib.SMTPException, OSError, TimeoutError) as exc:
        raise EmailDeliveryError("Unable to send email.") from exc


def send_verification_email(config, recipient, full_name, otp):
    html = f"""
    <div style="font-family:Segoe UI,Arial,sans-serif;background:#080D20;color:#F8FAFC;padding:32px">
      <div style="max-width:560px;margin:auto;background:#101832;border:1px solid #8B5CF6;border-radius:16px;padding:32px">
        <h1 style="margin-top:0;color:#22D3EE">MindCare AI</h1>
        <p>Hello {full_name},</p>
        <p>Use this verification code to activate your MindCare AI account:</p>
        <div style="font-size:32px;font-weight:bold;letter-spacing:10px;text-align:center;padding:20px;color:#F8FAFC;background:#080D20;border-radius:12px">{otp}</div>
        <p>This code expires in {config['OTP_EXPIRY_MINUTES']} minutes.</p>
        <p style="color:#FBBF24">Never share this code with anyone.</p>
        <p style="color:#94A3B8;font-size:13px">MindCare AI Security Team</p>
      </div>
    </div>
    """
    send_email(config, recipient, "Verify your MindCare AI account", html)


def send_password_reset_email(config, recipient, full_name, reset_url):
    html = f"""
    <div style="font-family:Segoe UI,Arial,sans-serif;background:#080D20;color:#F8FAFC;padding:32px">
      <div style="max-width:560px;margin:auto;background:#101832;border:1px solid #8B5CF6;border-radius:16px;padding:32px">
        <h1 style="margin-top:0;color:#22D3EE">MindCare AI</h1>
        <p>Hello {full_name},</p>
        <p>We received a request to reset your password.</p>
        <p><a href="{reset_url}" style="display:inline-block;padding:12px 20px;background:#8B5CF6;color:white;border-radius:8px;text-decoration:none">Reset password</a></p>
        <p>This link expires in {config['PASSWORD_RESET_EXPIRY_MINUTES']} minutes.</p>
        <p style="color:#94A3B8;font-size:13px">If you did not request this, you can safely ignore this email.</p>
      </div>
    </div>
    """
    send_email(config, recipient, "Reset your MindCare AI password", html)


def send_password_changed_email(config, recipient, full_name):
    html = f"""
    <div style="font-family:Segoe UI,Arial,sans-serif;background:#080D20;color:#F8FAFC;padding:32px">
      <div style="max-width:560px;margin:auto;background:#101832;border:1px solid #8B5CF6;border-radius:16px;padding:32px">
        <h1 style="margin-top:0;color:#22D3EE">MindCare AI</h1>
        <p>Hello {full_name},</p>
        <p>Your password was changed successfully.</p>
        <p style="color:#94A3B8;font-size:13px">If you did not make this change, contact the account administrator immediately.</p>
      </div>
    </div>
    """
    send_email(config, recipient, "Your MindCare AI password has changed", html)
