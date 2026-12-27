import secrets
import hashlib

from datetime import timedelta
from decimal import Decimal

from fastapi import HTTPException

from api.app.models.reservation import ReservationCreate
from api.app.repositories.reservation_repository import ReservationRepository
from api.app.services.storage_service import StorageService


class ReservationService:

    def __init__(
        self,
        repository: ReservationRepository,
        storage_service: StorageService
    ):
        self.repository = repository
        self.storage_service = storage_service

    def create_reservation(
        self,
        reservation: ReservationCreate
    ) -> dict:

        number_of_days = (
            reservation.end_date - reservation.start_date
        ).days + 1

        if not 1 <= number_of_days <= 366:
            raise HTTPException(
                status_code=422,
                detail="Invalid reservation dates"
            )

        days = [
            (
                reservation.start_date + timedelta(days=i)
            ).isoformat()
            for i in range(number_of_days)
        ]

        token = secrets.token_urlsafe(32)

        token_hash = hashlib.sha256(
            token.encode()
        ).hexdigest()

        def build_record(equipment: dict) -> dict:

            daily_price = Decimal(
                str(equipment["daily_price"])
            )

            total_price = daily_price * number_of_days

            return {
                "equipment_id": reservation.equipment_id,
                "equipment_name": equipment["name"],
                "email": str(reservation.email),
                "from": reservation.start_date.isoformat(),
                "to": reservation.end_date.isoformat(),
                "daily_price": float(daily_price),
                "total_price": float(total_price),
                "token_hash": token_hash,
                "pdf_path": None
            }

        reservation_id, record = self.repository.create(
            reservation.equipment_id,
            days,
            build_record
        )

        return {
            "id": reservation_id,
            "token": token,
            "total_price": record["total_price"]
        }

    def get_reservation(
        self,
        reservation_id: str,
        token: str
    ) -> dict:

        reservation = self.repository.find_by_id(
            reservation_id
        )

        if reservation is None:
            raise HTTPException(
                status_code=404,
                detail="Reservation not found"
            )

        token_hash = hashlib.sha256(
            token.encode()
        ).hexdigest()

        if not secrets.compare_digest(
            token_hash,
            reservation["token_hash"]
        ):
            raise HTTPException(
                status_code=401,
                detail="Invalid reservation token"
            )

        pdf_url = None

        if reservation["pdf_path"] is not None:

            pdf_url = self.storage_service.generate_signed_url(
                reservation["pdf_path"]
            )

        return {
            "equipment_id": reservation["equipment_id"],
            "from": reservation["from"],
            "to": reservation["to"],
            "total_price": reservation["total_price"],
            "pdf_url": pdf_url
        }