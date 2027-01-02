from __future__ import annotations

from contextvars import ContextVar
import time
from dataclasses import dataclass, field


@dataclass
class AgentRuntime:
    query: str
    parsed: dict
    weights: dict
    hourly_rate_pkr: float
    prefer_live: bool
    trace: list = field(default_factory=list)
    validation: dict | None = None
    budget: dict | None = None
    search: dict | None = None
    compare_search: dict | None = None
    ranking: dict | None = None
    surge: dict | None = None
    explanation: dict | None = None
    error: dict | None = None
    credits_spent: int = 0
    fare_history: dict | None = None
    prediction: dict | None = None
    model_evaluation: dict | None = None
    price_alert: dict | None = None
    ground_travel: dict | None = None
    fog_risk: dict | None = None
    holidays: dict | None = None
    started_at: float = field(default_factory=time.perf_counter)
    last_step_at: float = field(default_factory=time.perf_counter)


_runtime: ContextVar[AgentRuntime | None] = ContextVar("fareradar_runtime", default=None)


def set_runtime(runtime: AgentRuntime):
    return _runtime.set(runtime)


def get_runtime() -> AgentRuntime:
    runtime = _runtime.get()
    if runtime is None:
        raise RuntimeError("Agent runtime is not initialized")
    return runtime


def reset_runtime(token) -> None:
    _runtime.reset(token)


def record_step(name: str, inputs: dict, output: dict, status: str = "ok") -> None:
    runtime = get_runtime()
    now = time.perf_counter()
    latency_ms = round((now - runtime.last_step_at) * 1000, 2)
    runtime.last_step_at = now
    runtime.trace.append(
        {
            "step": len(runtime.trace) + 1,
            "tool": name,
            "status": status,
            "input": inputs,
            "output": output,
            "latency_ms": latency_ms,
        }
    )
