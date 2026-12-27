from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field


class EquipmentCreate(BaseModel):

    model_config = ConfigDict(
        extra="allow",
        str_strip_whitespace=True
    )

    name: str = Field(min_length=1)

    daily_price: Decimal = Field(
        gt=0,
        max_digits=12,
        decimal_places=2
    )