from pydantic import BaseModel

from app.schemas.common import IdOutput, UtcTimestamp


class EvidencePackOut(BaseModel):
    """The storage key is left out on purpose. It must never reach a client."""

    transaction_id: IdOutput
    filename: str
    generated_at: UtcTimestamp
    download_url: str
