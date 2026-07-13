from pydantic import BaseModel, Field


class LatencySimulationRequest(BaseModel):
    delay_ms: int = Field(ge=100, le=10_000)


class HttpErrorSimulationRequest(BaseModel):
    status_code: int = Field(ge=500, le=504)


class CpuSimulationRequest(BaseModel):
    duration_seconds: int = Field(ge=1, le=15)
    intensity_percent: int = Field(ge=10, le=80)
