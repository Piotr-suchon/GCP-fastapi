from datetime import date

from fastapi import APIRouter, Depends, File, Query, UploadFile

from api.app.models.equipment import EquipmentCreate
from api.app.services.equipment_service import EquipmentService
from api.app.security.auth import verify_employee


def create_router(service: EquipmentService) -> APIRouter:

    router = APIRouter(
        prefix="/equipment",
        tags=["Equipment"]
    )

    @router.get("")
    def get_equipment(
        date_from: date | None = Query(None, alias="from"),
        date_to: date | None = Query(None, alias="to")
    ):
        return service.get_equipment(date_from, date_to)

    @router.post(
        "",
        status_code=201,
        dependencies=[Depends(verify_employee)]
    )
    def add_equipment(equipment: EquipmentCreate):

        equipment_id = service.add_equipment(equipment)

        return {"id": equipment_id}

    @router.post(
        "/{equipment_id}/image",
        dependencies=[Depends(verify_employee)]
    )
    def upload_image(
        equipment_id: str,
        image: UploadFile = File(...)
    ):
        image_url = service.upload_image(equipment_id, image)

        return {"image_url": image_url}

    return router