from fastapi import APIRouter, Depends

from api.app.models.reservation import ReservationCreate
from api.app.services.reservation_service import ReservationService
from api.app.security.auth import get_reservation_token


def create_router(service: ReservationService) -> APIRouter:

    router = APIRouter(
        prefix="/reservations",
        tags=["Reservations"]
    )

    @router.post("", status_code=201)
    def create_reservation(reservation: ReservationCreate):

        return service.create_reservation(reservation)

    @router.get("/{reservation_id}")
    def get_reservation(
        reservation_id: str,
        token: str = Depends(get_reservation_token)
    ):
        return service.get_reservation(reservation_id, token)

    return router