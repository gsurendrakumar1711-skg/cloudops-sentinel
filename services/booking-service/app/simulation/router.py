import asyncio
from datetime import UTC, datetime
from time import perf_counter
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.observability.metrics import (
    DatabaseTimer,
    SIMULATION_EVENTS,
    observe_database_error,
)
from app.simulation.cpu import cpu_controller
from app.simulation.schemas import (
    CpuSimulationRequest,
    HttpErrorSimulationRequest,
    LatencySimulationRequest,
)


def simulation_is_enabled(request: Request) -> None:
    if not request.app.state.settings.simulation_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


router = APIRouter(
    prefix="/simulation",
    tags=["local-simulation"],
    dependencies=[Depends(simulation_is_enabled)],
)
DatabaseSession = Annotated[Session, Depends(get_db)]


@router.post("/latency")
async def simulate_latency(payload: LatencySimulationRequest) -> dict[str, Any]:
    SIMULATION_EVENTS.labels(simulation_type="latency", result="started").inc()
    started_at = perf_counter()
    await asyncio.sleep(payload.delay_ms / 1000)
    elapsed_ms = round((perf_counter() - started_at) * 1000, 3)
    SIMULATION_EVENTS.labels(simulation_type="latency", result="completed").inc()
    return {
        "simulation_type": "latency",
        "requested_delay_ms": payload.delay_ms,
        "actual_elapsed_ms": elapsed_ms,
        "status": "completed",
    }


@router.post("/http-error")
def simulate_http_error(payload: HttpErrorSimulationRequest) -> JSONResponse:
    if payload.status_code not in {500, 502, 503, 504}:
        SIMULATION_EVENTS.labels(simulation_type="http_error", result="rejected").inc()
        raise HTTPException(status_code=422, detail="Supported status codes: 500, 502, 503, 504")
    SIMULATION_EVENTS.labels(simulation_type="http_error", result="started").inc()
    SIMULATION_EVENTS.labels(simulation_type="http_error", result="completed").inc()
    return JSONResponse(
        status_code=payload.status_code,
        content={
            "simulation_type": "http_error",
            "status": "completed",
            "message": f"Controlled local HTTP {payload.status_code} simulation",
        },
    )


@router.post("/database-check")
def simulate_database_check(db: DatabaseSession) -> JSONResponse:
    SIMULATION_EVENTS.labels(simulation_type="database_check", result="started").inc()
    timer = DatabaseTimer("simulation_check")
    try:
        db.execute(text("SELECT 1"))
        SIMULATION_EVENTS.labels(simulation_type="database_check", result="completed").inc()
        return JSONResponse(
            status_code=200,
            content={"simulation_type": "database_check", "status": "reachable"},
        )
    except Exception as exc:
        observe_database_error("simulation_check", exc)
        SIMULATION_EVENTS.labels(simulation_type="database_check", result="failed").inc()
        return JSONResponse(
            status_code=503,
            content={"simulation_type": "database_check", "status": "unavailable"},
        )
    finally:
        timer.observe()


@router.post("/cpu", status_code=status.HTTP_202_ACCEPTED)
def simulate_cpu(payload: CpuSimulationRequest) -> dict[str, Any]:
    simulation = cpu_controller.start(payload.duration_seconds, payload.intensity_percent)
    if simulation is None:
        SIMULATION_EVENTS.labels(simulation_type="cpu", result="rejected").inc()
        raise HTTPException(status_code=409, detail="A CPU simulation is already active")
    SIMULATION_EVENTS.labels(simulation_type="cpu", result="started").inc()
    return {
        "simulation_type": "cpu",
        "status": "accepted",
        "start_timestamp": simulation["started_at"],
        "expected_completion_timestamp": simulation["expected_end_at"],
        "accepted_duration_seconds": payload.duration_seconds,
        "accepted_intensity_percent": payload.intensity_percent,
    }


@router.get("/status")
def simulation_status() -> dict[str, Any]:
    return cpu_controller.status()
