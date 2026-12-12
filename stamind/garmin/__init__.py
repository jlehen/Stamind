"""Direct Garmin Connect ingestion (DESIGN_garmin_direct_pull.md): `client` logs in and fetches,
`sync` ingests and orchestrates, `derived` recomputes the stored PMC and baselines with the maths
in `stamind/analytics/`. Everything is re-exported so ``patch.object(garmin, ...)`` keeps
working; AGENTS.md calls that debt, not precedent.
"""
from stamind.config import config
from stamind.garmin.client import GarminAuthRequired, GarminClient
from stamind.garmin.derived import (
    _mean_std, pmc_history_start, warmup_cutoff, recompute_derived, _write_derived,
    backfill_tss
)
from stamind.garmin.sync import (
    _ingest_activities, _ingest_metrics, _int_or_none, connect, pull, _sync_calendar_signals,
    _pull_command, _contiguous_regions, ensure_data, _warn_manual, _remember, reset_memo,
    _safe_round
)
