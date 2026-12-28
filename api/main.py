import os
import uvicorn

from fastapi import FastAPI
from google.cloud import firestore

from api.app.config import (
    GCP_PROJECT_ID,
    GCS_IMAGES_BUCKET,
    GCS_REPORTS_BUCKET,
    SIGNING_SERVICE_ACCOUNT
)

from api.app.repositories.equipment_repository import EquipmentRepository
from api.app.repositories.reservation_repository import ReservationRepository

from api.app.services.equipment_service import EquipmentService
from api.app.services.reservation_service import ReservationService
from api.app.services.storage_service import StorageService

from api.app.controllers.equipment_controller import create_router as equipment_router
from api.app.controllers.reservation_controller import create_router as reservation_router


app = FastAPI(title="Equipment Rental API")


# Initialize Firestore
db = firestore.Client(
        project=GCP_PROJECT_ID,
        database="equipment-api"
    )


# Initialize repositories
equipment_repository = EquipmentRepository(db)
reservation_repository = ReservationRepository(db)


# Initialize services
storage_service = StorageService(
    project_id=GCP_PROJECT_ID,
    images_bucket=GCS_IMAGES_BUCKET,
    reports_bucket=GCS_REPORTS_BUCKET,
    signing_service_account=SIGNING_SERVICE_ACCOUNT
)

equipment_service = EquipmentService(
    equipment_repository,
    storage_service
)

reservation_service = ReservationService(
    reservation_repository,
    storage_service
)


# Register controllers
app.include_router(equipment_router(equipment_service))
app.include_router(reservation_router(reservation_service))


if __name__ == "__main__":
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8080"))
    )