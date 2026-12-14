"""Send one email through the configured SMTP server. Mailpit locally, real server later. Settings from .env file."""
import os
import smtplib
from email.message import EmailMessage

def send_email(to: str, subject: str, text: str, html: str | None = None, pdf: tuple[str, bytes] | None = None) -> None:
    msg = EmailMessage()
    msg["From"] = os.environ.get("MAIL_FROM", "Monocle <monocle@localhost>")
    msg["To"], msg["Subject"] = to, subject
    msg.set_content(text) 
    if html:
        msg.add_alternative(html, subtype="html") #for html client
    if pdf:
        filename, data = pdf
        msg.add_attachment(data, maintype="application", subtype="pdf", filename=filename)
    host, port = os.environ.get("SMTP_HOST", "localhost"), int(os.environ.get("SMTP_PORT", 1025))
    with smtplib.SMTP(host, port, timeout=30) as smtp:
        if os.environ.get("SMTP_USER"): #server encrypts connection then logs in with user/pass
            smtp.starttls()
            smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(msg)