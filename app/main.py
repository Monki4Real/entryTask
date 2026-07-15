import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, status
from fastapi.responses import JSONResponse

from app.database import engine, AsyncSessionLocal
from app.services import PaymentService
from app.schemas import (
    CreateOperationRequest,
    OperationResponse,
    SubmitResponse,
    EventResponse,
    ReceiptRequest,
)
from app.exceptions import ConflictError
from app.models import Base

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def create_tables():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting application...")

    await create_tables()

    async with AsyncSessionLocal() as session:
        service = PaymentService(session)
        await service.recover_processing_operations()

    logger.info("Application started")
    yield

    logger.info("Shutting down...")
    await engine.dispose()


app = FastAPI(
    title="Payment Service",
    description="Сервис для обработки платежей",
    version="1.0.0",
    lifespan=lifespan,
)


@app.exception_handler(ConflictError)
async def conflict_error_handler(request, exc):
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={"detail": str(exc)},
    )


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/operations", status_code=status.HTTP_201_CREATED)
async def create_operation(data: CreateOperationRequest):
    async with AsyncSessionLocal() as session:
        service = PaymentService(session)
        operation = await service.create_operation(data)
        return OperationResponse(
            operationId=operation.id,
            amount=operation.amount,
            currency=operation.currency,
            description=operation.description,
            status=operation.status,
            providerPaymentId=operation.provider_payment_id,
        )


@app.post("/operations/{operation_id}/submit")
async def submit_operation(operation_id: str):
    async with AsyncSessionLocal() as session:
        service = PaymentService(session)
        operation = await service.submit_operation(operation_id)

        status_code = (
            status.HTTP_202_ACCEPTED
            if operation.status == "PROCESSING"
            else status.HTTP_200_OK
        )

        return JSONResponse(
            status_code=status_code,
            content=SubmitResponse(
                operationId=operation.id,
                status=operation.status,
                providerPaymentId=operation.provider_payment_id,
            ).model_dump(),
        )


@app.post("/receipts", status_code=status.HTTP_204_NO_CONTENT)
async def process_receipt(receipt: ReceiptRequest):
    async with AsyncSessionLocal() as session:
        service = PaymentService(session)
        await service.process_receipt(receipt)


@app.get("/operations/{operation_id}")
async def get_operation(operation_id: str):
    async with AsyncSessionLocal() as session:
        service = PaymentService(session)
        operation = await service.get_operation(operation_id)
        return OperationResponse(
            operationId=operation.id,
            amount=operation.amount,
            currency=operation.currency,
            description=operation.description,
            status=operation.status,
            providerPaymentId=operation.provider_payment_id,
        )


@app.get("/operations/{operation_id}/events")
async def get_events(operation_id: str):
    async with AsyncSessionLocal() as session:
        service = PaymentService(session)
        events = await service.get_events(operation_id)
        return [
            EventResponse(
                eventId=e.event_number,
                type=e.event_type,
                fromStatus=e.from_status,
                toStatus=e.to_status,
                message=e.message,
                occurredAt=e.occurred_at,
            )
            for e in events
        ]
