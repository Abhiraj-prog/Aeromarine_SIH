import base64
import io
import logging
import os
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Dict, Optional

import httpx
from fpdf import FPDF
from PIL import Image

logger = logging.getLogger("aeromarine.automation")
logger.setLevel(logging.INFO)
if not logger.handlers:
    ch = logging.StreamHandler()
    ch.setFormatter(logging.Formatter("[%(asctime)s] [%(levelname)s] [Automation] %(message)s"))
    logger.addHandler(ch)

REPORTS_DIR = Path(__file__).resolve().parent / "generated_reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)


class OilSpillIncidentPDF(FPDF):
    def header(self):
        # Header banner
        self.set_fill_color(15, 23, 42)  # Dark slate navy
        self.rect(0, 0, 210, 26, "F")
        self.set_text_color(255, 255, 255)
        self.set_font("Helvetica", "B", 13)
        self.set_xy(12, 5)
        self.cell(0, 8, "AEROMARINE AI -- MARITIME INTELLIGENCE COMMAND", ln=True)
        self.set_font("Helvetica", "", 8.5)
        self.set_text_color(148, 163, 184)
        self.set_xy(12, 13)
        self.cell(0, 6, "AUTONOMOUS EMERGENCY OIL SPILL INCIDENT ASSESSMENT REPORT", ln=True)
        self.ln(10)

    def footer(self):
        self.set_y(-15)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(148, 163, 184)
        self.cell(
            0,
            10,
            f"AeroMarine AI Autonomous Incident System  |  Page {self.page_no()}/{{nb}}  |  CONFIDENTIAL - MARITIME LAW ENFORCEMENT",
            align="C",
        )


def generate_pdf_report(
    incident_id: str,
    timestamp_utc: str,
    confidence: float,
    area_km2: float,
    severity: str,
    coordinates: str,
    overlay_png_b64: Optional[str] = None,
    image_type: str = "SAR Radar / Satellite",
    model_name: str = "best_model.h5 (U-Net 77-Layer Segmentation)",
    original_size: Optional[Dict[str, int]] = None,
) -> Path:
    """Generates a professional Maritime Oil Spill Incident Report PDF and saves it to generated_reports/."""
    pdf = OilSpillIncidentPDF()
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    # Title & Metadata
    pdf.set_font("Helvetica", "B", 14)
    if severity.upper() == "CRITICAL":
        pdf.set_text_color(225, 29, 72)
    else:
        pdf.set_text_color(234, 88, 12)
    pdf.cell(0, 8, f"ALERT: [{severity.upper()}] SATELLITE SPILL DETECTION", ln=True)

    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(51, 65, 85)
    pdf.cell(0, 5, f"Incident Identification: {incident_id}", ln=True)
    pdf.cell(0, 5, f"Analysis Time (UTC): {timestamp_utc}", ln=True)
    pdf.ln(3)

    # Key Telemetry Table
    pdf.set_fill_color(241, 245, 249)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(95, 7, " TELEMETRY PARAMETER", border=1, fill=True)
    pdf.cell(95, 7, " DETECTED VALUE", border=1, ln=True, fill=True)

    pdf.set_font("Helvetica", "", 9)
    # Sanitize coordinates string to avoid non-ASCII degree symbols in default Helvetica
    clean_coords = coordinates.replace("°", " deg ")
    telemetry_rows = [
        ("Incident Classification", f"Autonomous Detection - {severity.upper()} SEVERITY"),
        ("Model Confidence Score", f"{confidence:.1f}% (Sigmoid Pixel Mean)"),
        ("Estimated Slick Surface Area", f"{area_km2:.2f} sq km"),
        ("Center Coordinates (Estimated)", clean_coords),
        ("Sensor Imagery Mode", image_type),
        ("Resolution / Original Size", f"{original_size.get('width', 0)} x {original_size.get('height', 0)} px" if original_size else "256 x 256 px"),
        ("Segmentation Model Used", model_name),
        ("Autonomous Pipeline Trigger", "Threshold Exceeded (Zero-Click Autonomous Pipeline)"),
    ]

    for param, val in telemetry_rows:
        pdf.cell(95, 6, f"  {param}", border=1)
        pdf.set_font("Helvetica", "B" if "Score" in param or "Area" in param else "", 9)
        pdf.cell(95, 6, f"  {val}", border=1, ln=True)
        pdf.set_font("Helvetica", "", 9)

    pdf.ln(5)

    # Embed Visual Segmentation Mask if available
    if overlay_png_b64:
        try:
            raw_png = base64.b64decode(overlay_png_b64)
            img = Image.open(io.BytesIO(raw_png))
            temp_img_path = REPORTS_DIR / f"_temp_{incident_id}_overlay.png"
            img.save(temp_img_path, format="PNG")

            pdf.set_font("Helvetica", "B", 10)
            pdf.set_text_color(15, 23, 42)
            pdf.cell(0, 6, "AI Segmentation Probability Mask:", ln=True)
            pdf.set_font("Helvetica", "I", 8)
            pdf.set_text_color(100, 116, 139)
            pdf.cell(0, 4, "High-probability hydrocarbon film highlighted in magenta alpha layer.", ln=True)
            pdf.ln(2)

            pdf.image(str(temp_img_path), x=55, y=pdf.get_y(), w=100)
            pdf.set_y(pdf.get_y() + 104)

            if temp_img_path.exists():
                temp_img_path.unlink()
        except Exception as e:
            logger.warning(f"Could not render overlay mask in PDF: {e}")
            pdf.ln(2)

    # Operational Response Directives
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 6, "Standard Tactical Directives & Recommended Immediate Action:", ln=True)
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_text_color(71, 85, 105)
    directives = [
        "1. Immediate AIS Cross-Correlation: Verify closest commercial watercraft and tankers along the track.",
        "2. Maritime Patrol Aircraft (MPA) / UAV Dispatch: Vector reconnaissance asset to confirm visual sheen.",
        "3. Coast Guard Incident Notification: Escalate report to regional Marine Safety Unit and port authorities.",
        "4. Boom Containment Deployment: Pre-alert spill response vessels for primary deflection booming.",
    ]
    for d in directives:
        pdf.cell(0, 5, d, ln=True)

    pdf_path = REPORTS_DIR / f"{incident_id}.pdf"
    pdf.output(str(pdf_path))
    logger.info(f"Generated incident report PDF at {pdf_path}")
    return pdf_path


def send_email_report(
    incident_id: str,
    pdf_path: Path,
    telemetry: Dict[str, Any],
) -> Dict[str, Any]:
    """Sends an email with the PDF attached via SMTP credentials from environment variables."""
    smtp_host = os.getenv("SMTP_HOST")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER")
    smtp_pass = os.getenv("SMTP_APP_PASSWORD")
    authority_email = os.getenv("AUTHORITY_EMAIL")

    if not smtp_host or not smtp_user or not smtp_pass or not authority_email:
        logger.info("SMTP credentials not fully configured in .env; skipping email dispatch (logged for verification).")
        return {"status": "skipped", "reason": "SMTP credentials not configured"}

    try:
        msg = EmailMessage()
        msg["Subject"] = f"CRITICAL MARITIME ALERT: Oil Spill Detected ({incident_id}) - {telemetry.get('area_km2', 0)} km2"
        msg["From"] = smtp_user
        msg["To"] = authority_email

        body = (
            f"EMERGENCY MARITIME INCIDENT NOTIFICATION\n"
            f"-----------------------------------------\n"
            f"Incident ID   : {incident_id}\n"
            f"UTC Timestamp : {telemetry.get('timestamp_utc')}\n"
            f"Severity      : {telemetry.get('severity')}\n"
            f"Confidence    : {telemetry.get('confidence')}%\n"
            f"Affected Area : {telemetry.get('area_km2')} km2\n"
            f"Coordinates   : {telemetry.get('coordinates')}\n\n"
            f"An autonomous deep learning assessment has identified significant hydrocarbon slick formation.\n"
            f"The full operational PDF report has been attached to this dispatch.\n\n"
            f"-- AeroMarine AI Autonomous Watcher"
        )
        msg.set_content(body)

        with open(pdf_path, "rb") as f:
            pdf_bytes = f.read()

        msg.add_attachment(
            pdf_bytes,
            maintype="application",
            subtype="pdf",
            filename=f"{incident_id}.pdf",
        )

        with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)

        logger.info(f"Successfully sent incident report email to {authority_email}")
        return {"status": "sent", "recipient": authority_email}
    except Exception as e:
        logger.error(f"Failed to send email report: {e}")
        return {"status": "failed", "error": str(e)}


async def send_webhook_alert(
    incident_id: str,
    telemetry: Dict[str, Any],
    report_download_url: str,
) -> Dict[str, Any]:
    """Dispatches webhook alert to configured Slack/Discord/Custom HTTP endpoint."""
    webhook_url = os.getenv("ALERT_WEBHOOK_URL")
    if not webhook_url:
        logger.info("ALERT_WEBHOOK_URL not configured in .env; skipping webhook dispatch (logged for verification).")
        return {"status": "skipped", "reason": "ALERT_WEBHOOK_URL not configured"}

    payload = {
        "text": f"ALERT: *CRITICAL MARITIME OIL SPILL DETECTED* [{incident_id}]\n"
                f"- *Severity:* {telemetry.get('severity', 'HIGH')}\n"
                f"- *Confidence:* {telemetry.get('confidence')}%\n"
                f"- *Affected Area:* {telemetry.get('area_km2')} km2\n"
                f"- *Coordinates:* {telemetry.get('coordinates')}\n"
                f"- *Report URL:* {report_download_url}",
        "incident_id": incident_id,
        "telemetry": telemetry,
        "report_url": report_download_url,
    }

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(webhook_url, json=payload)
            logger.info(f"Webhook alert dispatched to {webhook_url}, status code: {resp.status_code}")
            return {"status": "dispatched", "status_code": resp.status_code}
    except Exception as e:
        logger.error(f"Failed to dispatch webhook alert: {e}")
        return {"status": "failed", "error": str(e)}


async def execute_autonomous_reporting_pipeline(
    incident_id: str,
    confidence: float,
    area_km2: float,
    overlay_png_b64: Optional[str] = None,
    image_type: str = "SAR Radar / Satellite",
    original_size: Optional[Dict[str, int]] = None,
    coordinates: str = "1.264 N, 103.820 E",
    base_url: str = "http://127.0.0.1:8000",
    suspect_vessel: Optional[str] = None,
) -> Dict[str, Any]:
    """Generates PDF and dispatches alerts asynchronously without interrupting inference response."""
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    severity = "CRITICAL" if area_km2 >= 10.0 or confidence >= 90.0 else "HIGH"

    telemetry = {
        "incident_id": incident_id,
        "timestamp_utc": now_utc,
        "confidence": confidence,
        "area_km2": area_km2,
        "severity": severity,
        "coordinates": coordinates,
        "image_type": image_type,
        "suspect_vessel": suspect_vessel or "Unidentified",
    }

    errors: list[str] = []
    pdf_path: Optional[Path] = None
    pdf_generated = False

    # 1. Generate PDF
    try:
        pdf_path = generate_pdf_report(
            incident_id=incident_id,
            timestamp_utc=now_utc,
            confidence=confidence,
            area_km2=area_km2,
            severity=severity,
            coordinates=coordinates,
            overlay_png_b64=overlay_png_b64,
            image_type=image_type,
            original_size=original_size,
        )
        pdf_generated = pdf_path.exists()
    except Exception as exc:
        logger.error("PDF generation failed for %s: %s", incident_id, exc)
        errors.append(f"PDF: {exc}")

    report_download_url = f"{base_url.rstrip('/')}/reports/{incident_id}.pdf"

    # 2. Email Dispatch
    email_status: Dict[str, Any] = {"sent": False}
    try:
        if pdf_path is not None:
            email_status = send_email_report(incident_id, pdf_path, telemetry)
        else:
            email_status = {"sent": False, "reason": "pdf_missing"}
    except Exception as exc:
        logger.error("Email dispatch failed for %s: %s", incident_id, exc)
        email_status = {"sent": False, "reason": str(exc)}
        errors.append(f"Email: {exc}")

    # 3. Webhook Dispatch
    webhook_status: Dict[str, Any] = {"sent": False}
    try:
        webhook_status = await send_webhook_alert(incident_id, telemetry, report_download_url)
    except Exception as exc:
        logger.error("Webhook dispatch failed for %s: %s", incident_id, exc)
        webhook_status = {"sent": False, "reason": str(exc)}
        errors.append(f"Webhook: {exc}")

    email_sent = bool(email_status.get("sent", False))
    webhook_sent = bool(webhook_status.get("sent", False))
    dispatch_status = (
        "PDF generated; "
        + ("Email sent; " if email_sent else "Email skipped (SMTP not configured); ")
        + ("Webhook sent" if webhook_sent else "Webhook skipped (not configured)")
    )

    return {
        "incident_id": incident_id,
        "pdf_path": str(pdf_path) if pdf_path else None,
        "pdfGenerated": pdf_generated,
        "report_download_url": report_download_url,
        "email_status": email_status,
        "webhook_status": webhook_status,
        "emailSent": email_sent,
        "webhookSent": webhook_sent,
        "dispatchStatus": dispatch_status,
        "dispatchError": "; ".join(errors) if errors else None,
    }
