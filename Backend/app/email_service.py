import os
import smtplib

from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from dotenv import load_dotenv

# Đọc đúng file .env nằm ở thư mục Backend
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_PATH = os.path.join(BASE_DIR, ".env")

load_dotenv(ENV_PATH, override=True)

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_EMAIL = os.getenv("SMTP_EMAIL", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "").replace(" ", "").strip()


def send_otp_email(email: str, otp: str):
    if not SMTP_EMAIL:
        raise ValueError("SMTP_EMAIL is empty or not loaded")

    if not SMTP_PASSWORD:
        raise ValueError("SMTP_PASSWORD is empty or not loaded")

    # Tạo email
    message = MIMEMultipart("alternative")
    message["From"] = f"English Vocabulary App <{SMTP_EMAIL}>"
    message["To"] = email
    message["Subject"] = "Email Verification - English Vocabulary App"

    html_content = f"""
    <div style="font-family: Arial; padding: 20px;">
        <h2>English Vocabulary Learning App</h2>
        <p>Your verification code is:</p>
        <h1 style="color: #4F46E5; letter-spacing: 5px;">
            {otp}
        </h1>
        <p>This code expires in 5 minutes.</p>
    </div>
    """

    message.attach(MIMEText(html_content, "html", "utf-8"))

    # Gửi email bằng Gmail SMTP
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
        server.starttls()
        server.login(SMTP_EMAIL, SMTP_PASSWORD)
        server.sendmail(SMTP_EMAIL, email, message.as_string())

    return {"message": "OTP email sent successfully"}