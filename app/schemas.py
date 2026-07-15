from pydantic import BaseModel, Field, field_validator
from datetime import datetime
from typing import Optional
import re


class CreateOperationRequest(BaseModel):
    operationId: str = Field(..., min_length=1, max_length=64)
    amount: str
    currency: str
    description: str = Field(..., max_length=255)

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, v: str) -> str:
        if not re.match(r"^\d+\.\d{2}$", v):
            raise ValueError("Сумма должна быть форматом: XXXX.XX")
        try:
            if float(v) <= 0:
                raise ValueError("Сумма должна быть положительной")
        except ValueError:
            raise ValueError("Неверная сумма")
        return v

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, v: str) -> str:
        if v.upper() != "RUB":
            raise ValueError("Поддерживаются только рубли")
        return v.upper()


class OperationResponse(BaseModel):
    operationId: str
    amount: str
    currency: str
    description: str
    status: str
    providerPaymentId: Optional[str] = None


class SubmitResponse(BaseModel):
    operationId: str
    status: str
    providerPaymentId: Optional[str] = None


class EventResponse(BaseModel):
    eventId: int
    type: str
    fromStatus: Optional[str] = None
    toStatus: str
    message: str
    occurredAt: datetime


class ReceiptRequest(BaseModel):
    providerPaymentId: str
    operationId: str
    result: str
    message: str
    occurredAt: datetime

    @field_validator("result")
    @classmethod
    def validate_result(cls, v: str) -> str:
        if v not in ["COMPLETED", "REJECTED"]:
            raise ValueError("Результат должен быть COMPLETED или REJECTED")
        return v
