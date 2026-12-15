"""save_record 콜백 호출 도우미 - 콜백이 result_png 인자를 받을 수 있으면 결과 영상(PNG 바이트)도 함께 넘긴다."""
from __future__ import annotations

import inspect


def call_save_record(save_record, record: dict, result_png: bytes | None):
    try:
        params = inspect.signature(save_record).parameters.values()
        wants = any(p.name == "result_png" or p.kind is inspect.Parameter.VAR_KEYWORD for p in params)
    except (TypeError, ValueError):
        wants = False
    return save_record(record, result_png=result_png) if wants else save_record(record)
