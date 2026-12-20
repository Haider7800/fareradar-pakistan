from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    origin: str = Field(min_length=3, max_length=3)
    destination: str = Field(min_length=3, max_length=3)
    days_to_departure: int | None = Field(default=7)
    departure_date: str | None = None
    max_stops: int | None = Field(default=None, ge=0, le=3)
    max_price_pkr: int | None = Field(default=None, ge=1)
    price_weight: float = 0.60
    duration_weight: float = 0.25
    stops_weight: float = 0.15
    hourly_rate_pkr: float = Field(default=1500, ge=0, le=100000)
    prefer_live: bool = False


class AgentRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    price_weight: float = 0.60
    duration_weight: float = 0.25
    stops_weight: float = 0.15
    hourly_rate_pkr: float = Field(default=1500, ge=0, le=100000)
    prefer_live: bool = False
