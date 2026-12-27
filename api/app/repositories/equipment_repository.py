from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter


class EquipmentRepository:

    def __init__(self, db: firestore.Client):
        self.db = db
        self.collection = db.collection("equipment")

    def create(self, data: dict) -> str:
        document = self.collection.document()
        document.create(data)

        return document.id

    def find_by_id(self, equipment_id: str) -> dict | None:
        document = self.collection.document(equipment_id).get()

        if not document.exists:
            return None

        return {
            "id": document.id,
            **document.to_dict()
        }

    def find_all(self) -> list[dict]:
        return [
            {
                "id": document.id,
                **document.to_dict()
            }
            for document in self.collection.stream()
        ]

    def update_image_url(
        self,
        equipment_id: str,
        image_url: str
    ):
        self.collection.document(equipment_id).update({
            "image_url": image_url
        })

    def find_unavailable_ids(
        self,
        date_from: str,
        date_to: str
    ) -> set[str]:

        documents = (
            self.db.collection("equipment_locks")
            .where(filter=FieldFilter("day", ">=", date_from))
            .where(filter=FieldFilter("day", "<=", date_to))
            .stream()
        )

        return {
            document.get("equipment_id")
            for document in documents
        }