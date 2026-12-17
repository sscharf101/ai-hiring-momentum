from __future__ import annotations

from datetime import datetime, timezone
import json
import time
import traceback

from tenacity import (
    retry, retry_if_exception_type, stop_after_attempt,
    wait_exponential_jitter
)

import config
from db import record_source_health
from jobs import collect_live
from prices import update_prices
from ats import collect_peers


RETRYABLE = (TimeoutError, ConnectionError, OSError)


def _retry_decorator():
    return retry(
        retry=retry_if_exception_type(Exception),
        stop=stop_after_attempt(config.HTTP_RETRY_ATTEMPTS),
        wait=wait_exponential_jitter(
            initial=config.HTTP_RETRY_MIN_WAIT_SECONDS,
            max=config.HTTP_RETRY_MAX_WAIT_SECONDS,
        ),
        reraise=True,
    )


def run_source(
    source_name: str,
    function,
    expected_min_rows: int = 0,
) -> dict:
    started = time.perf_counter()
    checked_at = datetime.now(timezone.utc).isoformat()

    @_retry_decorator()
    def execute():
        return function()

    try:
        result = execute()
        if isinstance(result, dict):
            rows = int(result.get("total", result.get("rows", 0)) or 0)
            metadata = result
        else:
            rows = int(result or 0)
            metadata = {"result": result}

        status = "success"
        error_type = ""
        error_message = ""

        if rows < expected_min_rows:
            status = "warning"
            error_message = (
                f"Received {rows} rows; expected at least {expected_min_rows}."
            )

        record = {
            "checked_at": checked_at,
            "source_name": source_name,
            "status": status,
            "rows_received": rows,
            "expected_min_rows": expected_min_rows,
            "latency_seconds": time.perf_counter() - started,
            "error_type": error_type,
            "error_message": error_message,
            "metadata_json": json.dumps(metadata, default=str),
        }
        record_source_health(record)
        return {
            "source": source_name,
            "status": status,
            "rows": rows,
            "result": result,
            "error": error_message,
        }
    except Exception as exc:
        record_source_health({
            "checked_at": checked_at,
            "source_name": source_name,
            "status": "failed",
            "rows_received": 0,
            "expected_min_rows": expected_min_rows,
            "latency_seconds": time.perf_counter() - started,
            "error_type": type(exc).__name__,
            "error_message": str(exc),
            "metadata_json": json.dumps({
                "traceback": traceback.format_exc(limit=8)
            }),
        })
        return {
            "source": source_name,
            "status": "failed",
            "rows": 0,
            "result": None,
            "error": f"{type(exc).__name__}: {exc}",
        }


def run_core_collectors() -> list[dict]:
    return [
        run_source(
            "NBIS Greenhouse",
            collect_live,
            expected_min_rows=config.MIN_EXPECTED_NBIS_JOBS,
        ),
        run_source(
            "NBIS Price History",
            update_prices,
            expected_min_rows=100,
        ),
        run_source(
            "Peer Job Boards",
            collect_peers,
            expected_min_rows=1,
        ),
    ]
