import secrets

from fastapi import Depends, HTTPException
from fastapi.security import (
    HTTPBearer,
    HTTPAuthorizationCredentials
)

from api.app.config import EMPLOYEE_TOKEN


employee_security = HTTPBearer(
    scheme_name="EmployeeToken",
    auto_error=False
)

reservation_security = HTTPBearer(
    scheme_name="ReservationToken",
    auto_error=False
)


def verify_employee(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        employee_security
    )
):

    if (
        credentials is None
        or not EMPLOYEE_TOKEN
        or not secrets.compare_digest(
            credentials.credentials.encode(),
            EMPLOYEE_TOKEN.encode()
        )
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid employee token",
            headers={"WWW-Authenticate": "Bearer"}
        )


def get_reservation_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        reservation_security
    )
) -> str:

    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Reservation token required",
            headers={"WWW-Authenticate": "Bearer"}
        )

    return credentials.credentials