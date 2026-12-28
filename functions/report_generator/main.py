import os
import json
import re
import unicodedata

from io import BytesIO
from pathlib import Path
from datetime import date
from xml.sax.saxutils import escape

import functions_framework

from google.cloud import storage, firestore
from google.api_core.exceptions import PreconditionFailed

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer
)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# Initialize Firestore
db = firestore.Client(
        project=GCP_PROJECT_ID,
        database="equipment-api"
    )

storage_client = storage.Client()

jobs_bucket = storage_client.bucket(
    os.environ["GCS_JOBS_BUCKET"]
)

reports_bucket = storage_client.bucket(
    os.environ["GCS_REPORTS_BUCKET"]
)


FONT = "Helvetica"

font_path = Path(__file__).parent / "fonts" / "DejaVuSans.ttf"
if font_path.exists():
    pdfmetrics.registerFont(
        TTFont("DejaVuSans", str(font_path))
    )
    FONT = "DejaVuSans"


def pdf_text(value):
    text = str(value)

    if FONT == "Helvetica":
        text = text.replace("ł", "l").replace("Ł", "L")

        text = (
            unicodedata.normalize("NFKD", text)
            .encode("ascii", "ignore")
            .decode("ascii")
        )

    return escape(text)


def create_pdf(reservation_id: str, reservation: dict) -> bytes:

    buffer = BytesIO()

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4
    )

    heading_style = ParagraphStyle(
        "Heading",
        fontName=FONT,
        fontSize=22,
        leading=28
    )

    text_style = ParagraphStyle(
        "Body",
        fontName=FONT,
        fontSize=12,
        leading=19
    )

    start = date.fromisoformat(reservation["from"])
    end = date.fromisoformat(reservation["to"])

    number_of_days = (end - start).days + 1

    fields = [
        ("Reservation ID", reservation_id),
        ("Equipment", reservation["equipment_name"]),
        ("Customer email", reservation["email"]),
        ("From", reservation["from"]),
        ("To", reservation["to"]),
        ("Number of days", number_of_days),
        ("Daily price", f'{reservation["daily_price"]:.2f} PLN'),
        ("Total price", f'{reservation["total_price"]:.2f} PLN')
    ]

    content = [
        Paragraph("Reservation confirmation", heading_style),
        Spacer(1, 25)
    ]

    for label, value in fields:

        content.append(
            Paragraph(
                f"{label}: {pdf_text(value)}",
                text_style
            )
        )

        content.append(Spacer(1, 8))

    document.build(content)

    return buffer.getvalue()


@functions_framework.cloud_event
def generate_report(cloud_event):

    event = cloud_event.data

    bucket_name = event["bucket"]
    filename = event["name"]

    if bucket_name != jobs_bucket.name:
        return

    match = re.fullmatch(
        r"jobs/([a-zA-Z0-9_-]+)\.json",
        filename
    )

    if match is None:
        return

    # Read the JSON file from the jobs bucket.
    job_blob = jobs_bucket.blob(
        filename,
        generation=int(event["generation"])
    )

    job_data = json.loads(
        job_blob.download_as_bytes()
    )

    reservation_id = job_data["reservation_id"]

    if reservation_id != match.group(1):
        return

    # Read reservation information from Firestore.
    reservation_ref = (
        db.collection("reservations")
        .document(reservation_id)
    )

    document = reservation_ref.get()

    if not document.exists:
        print("Reservation not found")
        return

    reservation = document.to_dict()

    if reservation.get("pdf_path"):
        print("PDF already generated")
        return

    # Generate PDF in memory.
    pdf = create_pdf(
        reservation_id,
        reservation
    )

    # Upload PDF to the reports bucket.
    pdf_path = f"reports/{reservation_id}.pdf"

    pdf_blob = reports_bucket.blob(pdf_path)

    pdf_blob.cache_control = "private, no-store"

    try:
        pdf_blob.upload_from_string(
            pdf,
            content_type="application/pdf",
            if_generation_match=0
        )

    except PreconditionFailed:
        print("PDF already exists in bucket")

    # Update the reservation in Firestore.
    reservation_ref.update({
        "pdf_path": pdf_path
    })

    print(f"Report generated: {pdf_path}")