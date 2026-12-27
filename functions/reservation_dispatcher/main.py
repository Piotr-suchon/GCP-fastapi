import os
import json
import re

import functions_framework

from google.cloud import storage
from google.api_core.exceptions import PreconditionFailed


storage_client = storage.Client()

jobs_bucket = storage_client.bucket(
    os.environ["GCS_JOBS_BUCKET"]
)


@functions_framework.cloud_event
def enqueue_reservation(cloud_event):

    attributes = cloud_event.get_attributes()

    if attributes.get("type") != \
            "google.cloud.firestore.document.v1.created":
        return

    document = (
        attributes.get("document")
        or attributes.get("subject", "")
    )

    match = re.fullmatch(
        r"(?:documents/)?reservations/([a-zA-Z0-9_-]+)",
        document
    )

    if match is None:
        return

    reservation_id = match.group(1)

    data = {
        "reservation_id": reservation_id
    }

    filename = f"jobs/{reservation_id}.json"

    blob = jobs_bucket.blob(filename)

    try:
        blob.upload_from_string(
            json.dumps(data),
            content_type="application/json",
            if_generation_match=0
        )

    except PreconditionFailed:
        print("Job already exists")
        return

    print(f"Created reservation job: {filename}")