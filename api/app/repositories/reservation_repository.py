from collections.abc import Callable

from fastapi import HTTPException
from google.cloud import firestore
from google.api_core.exceptions import AlreadyExists, Aborted


class ReservationRepository:

    def __init__(self, db: firestore.Client):
        self.db = db
        self.collection = db.collection("reservations")
        self.locks = db.collection("equipment_locks")

    def find_by_id(self, reservation_id: str) -> dict | None:
        document = self.collection.document(reservation_id).get()

        if not document.exists:
            return None

        return {
            "id": document.id,
            **document.to_dict()
        }

    def create(
        self,
        equipment_id: str,
        days: list[str],
        build_record: Callable[[dict], dict]
    ) -> tuple[str, dict]:

        reservation_ref = self.collection.document()

        equipment_ref = (
            self.db.collection("equipment")
            .document(equipment_id)
        )

        lock_refs = [
            self.locks.document(f"{equipment_id}_{day}")
            for day in days
        ]

        @firestore.transactional
        def reserve(transaction):

            equipment = equipment_ref.get(
                transaction=transaction
            )

            if not equipment.exists:
                raise HTTPException(
                    status_code=404,
                    detail="Equipment not found"
                )

            # Check whether any requested day is occupied.
            for lock in self.db.get_all(
                lock_refs,
                transaction=transaction
            ):
                if lock.exists:
                    raise HTTPException(
                        status_code=409,
                        detail="Equipment is already reserved"
                    )

            reservation = build_record(equipment.to_dict())

            # Create locks for every reserved day.
            for day, lock_ref in zip(days, lock_refs):

                transaction.create(lock_ref, {
                    "equipment_id": equipment_id,
                    "reservation_id": reservation_ref.id,
                    "day": day
                })

            # Create reservation within the same transaction.
            transaction.create(
                reservation_ref,
                reservation
            )

            return reservation

        try:
            reservation = reserve(
                self.db.transaction(max_attempts=5)
            )

        except AlreadyExists:
            raise HTTPException(
                status_code=409,
                detail="Equipment is already reserved"
            )

        except Aborted:
            raise HTTPException(
                status_code=503,
                detail="Please retry the reservation"
            )

        except ValueError as error:
            if isinstance(error.__cause__, Aborted):
                raise HTTPException(
                    status_code=503,
                    detail="Please retry the reservation"
                )
            raise

        return reservation_ref.id, reservation