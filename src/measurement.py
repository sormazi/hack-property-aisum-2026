"""Opt-in request-local benchmark accounting. Never records prompts, images or keys."""

from contextvars import ContextVar
from contextlib import contextmanager
from functools import wraps
import math, time

_ACTIVE = ContextVar("outfit_measurement", default=None)
_PHASE = ContextVar("outfit_measurement_phase", default="unspecified")


@contextmanager
def capture():
    records = []
    token = _ACTIVE.set(records)
    try:
        yield records
    finally:
        _ACTIVE.reset(token)


@contextmanager
def phase(name):
    token = _PHASE.set(name)
    try:
        yield
    finally:
        _PHASE.reset(token)


def measured(kind):
    def decorate(fn):
        @wraps(fn)
        async def wrapped(*args, **kwargs):
            records = _ACTIVE.get()
            if records is None:
                return await fn(*args, **kwargs)
            start = time.monotonic()
            record = dict(kind=kind, phase=_PHASE.get(), cost_usd=None)
            try:
                result = await fn(*args, **kwargs)
                record["status"] = "returned"
                if kind == "model" and isinstance(result, dict):
                    value = result.get("gateway_cost_usd")
                    if (
                        isinstance(value, (float, int))
                        and not isinstance(value, bool)
                        and math.isfinite(value)
                        and value >= 0
                    ):
                        record["cost_usd"] = value
                    usage = result.get("usage") or {}
                    record["tokens"] = {
                        k: usage[k]
                        for k in ["prompt_tokens", "completion_tokens", "total_tokens"]
                        if isinstance(usage.get(k), int)
                    }
                return result
            except BaseException as e:
                record.update(status="failed", error_type=type(e).__name__)
                raise
            finally:
                record["elapsed_ms"] = round((time.monotonic() - start) * 1000)
                records.append(record)

        return wrapped

    return decorate


def summary(records):
    models = [r for r in records if r["kind"] == "model"]
    providers = [r for r in records if r["kind"] == "provider"]
    known = [r["cost_usd"] for r in models if r["cost_usd"] is not None]
    return dict(
        model_calls=len(models),
        provider_tool_calls=len(providers),
        reported_model_cost_usd=sum(known)
        if models and len(known) == len(models)
        else None,
        observed_partial_model_cost_usd=sum(known) if known else None,
        model_cost_coverage=f"{len(known)}/{len(models)}",
        total_cost_usd=None,
        cost_status="Provider retrieval price unavailable; model cost only when the gateway reports it",
    )
