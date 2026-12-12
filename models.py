import os
from typing import Literal
from pydantic import BaseModel, Field, ConfigDict


class Message(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str = Field(min_length=1, max_length=12000)


class Chat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    messages: list[Message] = Field(min_length=1, max_length=40)
    model: Literal["auto", "swift", "atlas"] = "auto"
    strategy: Literal["balanced", "cost", "speed", "quality"] = "balanced"
    temperature: float = Field(default=0, ge=0, le=2)
    max_tokens: int = Field(default=128, ge=1, le=1024)
    stream: bool = False
    cache: bool = False
    fallback: bool = True
    expected: str | None = Field(default=None, max_length=300)


# Integer microdollars per token. All pricing is illustrative, including local models.
RATES = {"swift": 2, "atlas": 8}
PROVIDERS = {
    n: {
        "url": os.getenv(n.upper() + "_URL", f"http://{n}:8000/v1"),
        "model": os.getenv(n.upper() + "_MODEL", n),
        "key": os.getenv(n.upper() + "_KEY", ""),
    }
    for n in RATES
}
USERS = {
    os.getenv("DEMO_TOKEN", "demo-local"): (
        "demo",
        int(os.getenv("DAILY_MICRO", "500000")),
    ),
    "limited-local": ("limited", 400),
    "rate-local": ("rate", 500000),
}
