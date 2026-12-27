from datetime import date
from pydantic import BaseModel, EmailStr, Field


class ReservationCreate(BaseModel):

    equipment_id: str = Field(
        pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}$"
    )

    start_date: date = Field(alias="from")
    end_date: date = Field(alias="to")

    email: EmailStr