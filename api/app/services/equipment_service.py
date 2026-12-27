from datetime import date

from fastapi import HTTPException, UploadFile

from api.app.models.equipment import EquipmentCreate
from api.app.repositories.equipment_repository import EquipmentRepository
from api.app.services.storage_service import StorageService


class EquipmentService:

    def __init__(
        self,
        repository: EquipmentRepository,
        storage_service: StorageService
    ):
        self.repository = repository
        self.storage_service = storage_service

    def get_equipment(
        self,
        date_from: date | None,
        date_to: date | None
    ) -> list[dict]:

        equipment = self.repository.find_all()

        if date_from is None and date_to is None:
            return equipment

        if date_from is None or date_to is None:
            raise HTTPException(
                status_code=422,
                detail="Both dates must be provided"
            )

        days = (date_to - date_from).days + 1

        if not 1 <= days <= 366:
            raise HTTPException(
                status_code=422,
                detail="Invalid date range"
            )

        unavailable_ids = self.repository.find_unavailable_ids(
            date_from.isoformat(),
            date_to.isoformat()
        )

        return [
            item for item in equipment
            if item["id"] not in unavailable_ids
        ]

    def add_equipment(self, equipment: EquipmentCreate) -> str:

        data = equipment.model_dump(
            exclude={"id", "image_url"}
        )

        data["daily_price"] = float(equipment.daily_price)
        data["image_url"] = None

        return self.repository.create(data)

    def upload_image(
        self,
        equipment_id: str,
        image: UploadFile
    ) -> str:

        equipment = self.repository.find_by_id(equipment_id)

        if equipment is None:
            raise HTTPException(
                status_code=404,
                detail="Equipment not found"
            )

        image_url = self.storage_service.upload_image(
            equipment_id,
            image
        )

        self.repository.update_image_url(
            equipment_id,
            image_url
        )

        return image_url