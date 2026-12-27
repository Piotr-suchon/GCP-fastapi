import google.auth

from datetime import timedelta
from io import BytesIO
from uuid import uuid4

from fastapi import HTTPException, UploadFile
from google.auth.transport.requests import Request
from google.cloud import storage
from PIL import Image, ImageOps, UnidentifiedImageError


class StorageService:

    def __init__(
        self,
        project_id: str,
        images_bucket: str,
        reports_bucket: str,
        signing_service_account: str
    ):

        self.credentials, _ = google.auth.default(
            scopes=[
                "https://www.googleapis.com/auth/cloud-platform"
            ]
        )

        self.client = storage.Client(
            project=project_id,
            credentials=self.credentials
        )

        self.images_bucket = self.client.bucket(images_bucket)
        self.reports_bucket = self.client.bucket(reports_bucket)

        self.signing_service_account = signing_service_account

    def upload_image(
        self,
        equipment_id: str,
        image: UploadFile
    ) -> str:

        max_size = 8 * 1024 * 1024
        data = image.file.read(max_size + 1)

        if len(data) > max_size:
            raise HTTPException(
                status_code=413,
                detail="Image is too large"
            )

        try:
            with Image.open(BytesIO(data)) as original:

                if original.format not in {"JPEG", "PNG", "WEBP"}:
                    raise HTTPException(
                        status_code=415,
                        detail="Unsupported image format"
                    )

                if original.width * original.height > 25_000_000:
                    raise HTTPException(
                        status_code=413,
                        detail="Image resolution is too large"
                    )

                processed = ImageOps.exif_transpose(original)
                processed.thumbnail((2400, 2400))
                processed = processed.convert("RGB")

                output = BytesIO()
                processed.save(output, format="JPEG", quality=90)

        except Image.DecompressionBombError:
            raise HTTPException(
                status_code=413,
                detail="Image resolution is too large"
            )

        except (UnidentifiedImageError, OSError):
            raise HTTPException(
                status_code=415,
                detail="Invalid image"
            )

        filename = f"equipment/{equipment_id}/{uuid4().hex}.jpg"

        blob = self.images_bucket.blob(filename)

        blob.upload_from_string(
            output.getvalue(),
            content_type="image/jpeg",
            if_generation_match=0
        )

        return blob.public_url

    def generate_signed_url(self, filename: str) -> str:

        self.credentials.before_request(
            Request(),
            "POST",
            "https://iamcredentials.googleapis.com",
            {}
        )

        blob = self.reports_bucket.blob(filename)

        return blob.generate_signed_url(
            version="v4",
            expiration=timedelta(minutes=5),
            method="GET",
            service_account_email=self.signing_service_account,
            access_token=self.credentials.token
        )