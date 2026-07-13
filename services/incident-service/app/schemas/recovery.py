from pydantic import BaseModel, Field


class RecoveryAttemptRequest(BaseModel):
    policy_id: int = Field(gt=0)
    actor: str = Field(min_length=1, max_length=100)
    approval_confirmed: bool
    idempotency_key: str = Field(
        min_length=8,
        max_length=128,
        pattern=r"^[A-Za-z0-9._:-]+$",
    )
