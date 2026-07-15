import asyncio
import random
import httpx
import logging
from datetime import datetime, timezone
from typing import Optional, List
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception,
    before_sleep_log,
)

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.models import Operation, Event, SubmitAttempt
from app.schemas import CreateOperationRequest, ReceiptRequest
from app.config import settings
from app.exceptions import ConflictError, InvalidStateError, ProviderError
from app.database import get_session

logger = logging.getLogger(__name__)


class PaymentService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.http = httpx.AsyncClient(
            timeout=settings.PROVIDER_TIMEOUT, limits=httpx.Limits(max_connections=10)
        )

    async def create_operation(self, data: CreateOperationRequest) -> Operation:
        existing = await self.session.get(Operation, data.operationId)
        if existing:
            raise ConflictError(f"Operation {data.operationId} already exists")

        operation = Operation(
            id=data.operationId,
            amount=data.amount,
            currency=data.currency,
            description=data.description,
            status="CREATED",
        )
        self.session.add(operation)

        event = Event(
            operation_id=data.operationId,
            event_number=1,
            event_type="CREATED",
            from_status=None,
            to_status="CREATED",
            message="Operation created",
        )
        self.session.add(event)

        await self.session.commit()
        await self.session.refresh(operation)

        return operation

    async def submit_operation(self, operation_id: str) -> Operation:
        stmt = select(Operation).where(Operation.id == operation_id).with_for_update()
        result = await self.session.execute(stmt)
        operation = result.scalar_one_or_none()

        if not operation:
            raise ValueError(f"Operation {operation_id} not found")

        if operation.status in ["PROCESSING", "COMPLETED", "REJECTED"]:
            return operation

        if operation.status != "CREATED":
            raise InvalidStateError(
                f"Cannot submit operation in status {operation.status}"
            )

        try:
            attempt = SubmitAttempt(operation_id=operation_id)
            self.session.add(attempt)
            await self.session.flush()
        except Exception:
            await self.session.rollback()
            operation = await self.session.get(Operation, operation_id)
            return operation

        old_status = operation.status
        operation.status = "PROCESSING"

        event = Event(
            operation_id=operation_id,
            event_number=await self._get_next_event_number(operation_id),
            event_type="SUBMITTED",
            from_status=old_status,
            to_status="PROCESSING",
            message="Submit scheduled",
        )
        self.session.add(event)

        await self.session.commit()
        await self.session.refresh(operation)

        asyncio.create_task(self._send_to_provider(operation_id))

        return operation

    async def _get_next_event_number(self, operation_id: str) -> int:
        result = await self.session.execute(
            select(func.max(Event.event_number)).where(
                Event.operation_id == operation_id
            )
        )
        max_num = result.scalar()
        return (max_num or 0) + 1

    @retry(
        stop=stop_after_attempt(settings.MAX_RETRIES),
        wait=wait_exponential(multiplier=settings.RETRY_BASE_DELAY, min=0.5, max=30),
        retry=retry_if_exception(
            lambda e: isinstance(e, (httpx.TimeoutException, ProviderError))
        ),
        before_sleep=before_sleep_log(logger, logging.WARNING),
    )
    async def _send_to_provider(self, operation_id: str):
        async with get_session() as session:
            operation = await session.get(Operation, operation_id)
            if not operation:
                return

            try:
                response = await self.http.post(
                    f"{settings.PROVIDER_URL}/payments",
                    json={
                        "operationId": operation_id,
                        "amount": operation.amount,
                        "currency": operation.currency,
                    },
                    headers={
                        "Idempotency-Key": operation_id,
                        "X-Correlation-ID": operation_id,
                        "Content-Type": "application/json",
                    },
                )

                if response.status_code == 503:
                    raise ProviderError("Provider temporarily unavailable")

                if response.status_code >= 500:
                    raise ProviderError(f"Provider error: {response.status_code}")

                response.raise_for_status()
                data = response.json()

                if "providerPaymentId" in data:
                    operation = await session.get(Operation, operation_id)
                    if operation and not operation.provider_payment_id:
                        operation.provider_payment_id = data["providerPaymentId"]
                        await session.commit()

                logger.info(f"Provider request successful for {operation_id}")

            except httpx.TimeoutException:
                raise
            except Exception as e:
                logger.error(f"Error sending to provider: {e}")
                raise

    async def process_receipt(self, receipt: ReceiptRequest):
        stmt = (
            select(Operation)
            .where(Operation.id == receipt.operationId)
            .with_for_update()
        )
        result = await self.session.execute(stmt)
        operation = result.scalar_one_or_none()

        if not operation:
            return

        if operation.provider_payment_id:
            if operation.provider_payment_id != receipt.providerPaymentId:
                raise ConflictError(
                    f"ProviderPaymentId mismatch: {receipt.providerPaymentId} "
                    f"!= {operation.provider_payment_id}"
                )
        else:
            operation.provider_payment_id = receipt.providerPaymentId

        new_status = "COMPLETED" if receipt.result == "COMPLETED" else "REJECTED"

        if operation.status in ["COMPLETED", "REJECTED"]:
            return

        if operation.status != "PROCESSING":
            return

        old_status = operation.status
        operation.status = new_status

        event = Event(
            operation_id=receipt.operationId,
            event_number=await self._get_next_event_number(receipt.operationId),
            event_type=receipt.result,
            from_status=old_status,
            to_status=new_status,
            message=receipt.message,
        )
        self.session.add(event)

        stmt = select(SubmitAttempt).where(
            SubmitAttempt.operation_id == receipt.operationId
        )
        result = await self.session.execute(stmt)
        attempt = result.scalar_one_or_none()
        if attempt:
            await self.session.delete(attempt)

        await self.session.commit()

    async def get_operation(self, operation_id: str) -> Operation:
        operation = await self.session.get(Operation, operation_id)
        if not operation:
            raise ValueError(f"Operation {operation_id} not found")
        return operation

    async def get_events(self, operation_id: str) -> List[Event]:
        operation = await self.session.get(Operation, operation_id)
        if not operation:
            raise ValueError(f"Operation {operation_id} not found")

        result = await self.session.execute(
            select(Event)
            .where(Event.operation_id == operation_id)
            .order_by(Event.event_number)
        )
        return result.scalars().all()

    async def recover_processing_operations(self):
        result = await self.session.execute(
            select(Operation).where(Operation.status == "PROCESSING")
        )
        operations = result.scalars().all()

        for op in operations:
            stmt = select(SubmitAttempt).where(SubmitAttempt.operation_id == op.id)
            res = await self.session.execute(stmt)
            attempt = res.scalar_one_or_none()
            if attempt:
                asyncio.create_task(self._send_to_provider(op.id))

    async def close(self):
        await self.http.aclose()
