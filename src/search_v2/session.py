"""Drop-in VisualSession: neural selection before the unchanged evidence verifier."""

import asyncio
import os
import time
from ..visual import VisualSession
from .encoder import FrozenEncoder, RequestEmbeddings
from .policy import VERSION
from .shortlist import shortlist

_ENCODERS = {}
_ENCODER_LOCK = None


async def encoder():
    global _ENCODER_LOCK
    if _ENCODER_LOCK is None:
        _ENCODER_LOCK = asyncio.Lock()
    name = os.environ.get("SEARCH_V2_ENCODER", "siglip2")
    async with _ENCODER_LOCK:
        if name not in _ENCODERS:
            _ENCODERS[name] = await asyncio.to_thread(FrozenEncoder, name)
        return _ENCODERS[name]


class NeuralSession(VisualSession):
    def __init__(self, *args, mode="shadow", **kwargs):
        super().__init__(*args, **kwargs)
        self.mode = mode
        self.embedding_cache = None
        self.neural_sem = asyncio.Semaphore(1)
        self.shortlist_records = []
        self.telemetry["neural"] = dict(
            mode=mode,
            policy=VERSION,
            status="pending",
            records=self.shortlist_records,
            errors=[],
        )

    async def rank(self, *args, **kwargs):
        from copy import deepcopy

        groups, record = await super().rank(*args, **kwargs)
        return groups, deepcopy(record)

    async def __aexit__(self, *args):
        if self.embedding_cache:
            self.embedding_cache.clear()
        await super().__aexit__(*args)

    async def shortlist_pool(self, g, eligible, reference, intent, policy):
        start = time.monotonic()
        # Keep download and CPU concurrency bounded. No persistent product cache yet:
        # provider retention permission has not been established.
        async with self.neural_sem:
            try:
                model = await encoder()
                if self.embedding_cache is None:
                    self.embedding_cache = RequestEmbeddings(model, VERSION)
                from ..visual import VERSION as EVIDENCE_VERSION

                # Previously assessed current images cannot become new evidence just
                # because another query returned their IDs again.
                def already_assessed(p):
                    v = p.get("visual", {}).get(g["id"], {})
                    return (
                        bool(g.get("visual_reference_key"))
                        and v.get("reference_key") == g["visual_reference_key"]
                        and v.get("image_url") == p.get("image_url")
                        and v.get("variant_id") == p.get("variant_id")
                        and v.get("version") == EVIDENCE_VERSION
                        and v.get("status")
                        in {"assessed", "uncertain", "insufficient_visibility"}
                    )

                source = [p for p in eligible if not already_assessed(p)][:32]
                raws = await asyncio.gather(
                    *[self.fetch(p["image_url"]) for p in source],
                    return_exceptions=True,
                )
                usable = [(p, r) for p, r in zip(source, raws) if isinstance(r, bytes)]
                # Candidate crops are used only with explicit attributable provenance.
                # Without a garment detector, whole listing imagery is noisy; finalist
                # comparison still must isolate the relevant foreground garment.
                records = [(reference, g.get("crop"), True)] + [
                    (
                        r,
                        p.get("product_crop")
                        if p.get("product_crop_provenance") == "verified_detector"
                        else None,
                        False,
                    )
                    for p, r in usable
                ]
                vectors = await asyncio.to_thread(self.embedding_cache.batch, records)
                ranker = None
                if os.environ.get("SEARCH_V2_RANKER_PATH"):
                    from .ranker import Ranker

                    ranker = Ranker.load_validated(
                        os.environ["SEARCH_V2_RANKER_PATH"],
                        os.environ.get("SEARCH_V2_RANKER_SHA256"),
                        model.version,
                    )
                final, scores = shortlist(
                    dict(g, candidates=[p for p, _ in usable]),
                    vectors[0],
                    {p["id"]: v for (p, _), v in zip(usable, vectors[1:])},
                    k=min(self.max_candidates, 8),
                    intent=intent,
                    policy=policy,
                    ranker=ranker,
                )
                self.shortlist_records.append(
                    dict(
                        component_id=g["id"],
                        encoder=model.version,
                        ranker=os.environ["SEARCH_V2_RANKER_SHA256"]
                        if ranker
                        else "frozen-cosine",
                        ranker_dataset=ranker.artifact["dataset_sha256"]
                        if ranker
                        else None,
                        candidate_count=len(source),
                        download_failures=len(source) - len(usable),
                        shortlist=scores,
                        elapsed_ms=round((time.monotonic() - start) * 1000),
                        cache_hits=self.embedding_cache.hits,
                    )
                )
                self.telemetry["neural"]["status"] = "scored"
                return final if self.mode == "on" else eligible
            except Exception as e:
                # Fail open to legacy ordering, NEVER to verified eligibility.
                self.telemetry["neural"]["errors"].append(
                    dict(component_id=g["id"], error_type=type(e).__name__)
                )
                self.telemetry["neural"]["status"] = (
                    "legacy_fallback_encoder_unavailable"
                )
                return eligible


async def run(job, *, emit=None, is_current=None):
    from ..controller import run as legacy_run

    mode = job.get("search_pipeline", os.environ.get("SEARCH_V2_MODE", "off"))

    # Shadow is an operator-selected test worker, not doubled paid calls on all users.
    def factory(*args, **kwargs):
        return NeuralSession(*args, mode=mode, **kwargs)

    from copy import deepcopy

    work = deepcopy(job)
    if mode == "on" and work["request"].get("image_url"):
        for group in work["groups"]:
            group["_search_v2"] = True
    recovery_records = []
    if mode == "on":
        from .retrieval import recover
        from ..mcp_client import McpClient
        from ..search import call

        client = McpClient()
        try:
            req = work["request"]
            work["groups"], recovery_records = await recover(
                work["groups"],
                req["budget_cents"],
                req.get("character_intent", {}),
                req.get("search_policy", {}),
                client,
                call,
                is_current=is_current,
            )
        finally:
            await client.aclose()
    work["_v2_attempted_queries"] = [
        (r["component_id"], r["query"]) for r in recovery_records
    ]
    groups, result, logs, warnings = await legacy_run(
        work, emit=emit, is_current=is_current, session_factory=factory
    )
    from .encoder import SPECS

    name = os.environ.get("SEARCH_V2_ENCODER", "siglip2")
    actual = [
        record for log in logs for record in log.get("neural", {}).get("records", [])
    ]
    result["search_v2_versions"] = dict(
        mode=mode,
        encoder=actual[-1]["encoder"] if actual else None,
        encoder_configured="@".join(SPECS[name]),
        ranker=actual[-1]["ranker"] if actual else "legacy-ordering",
        policy=VERSION,
    )
    result["quality_controller"]["v2_initial_recovery_calls"] = len(recovery_records)
    return groups, result, recovery_records + logs, warnings
