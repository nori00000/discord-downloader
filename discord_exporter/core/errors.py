"""Classify DCE failures without mistaking IDs or channel names for HTTP codes."""

import re
from enum import Enum


class ErrorCode(str, Enum):
    AUTH = "AUTH"
    FORBIDDEN = "FORBIDDEN"
    NOT_FOUND = "NOT_FOUND"
    RATE = "RATE"
    NET = "NET"
    DCE = "DCE"
    IO = "IO"
    UNKNOWN = "UNKNOWN"


_HTTP_CODE = re.compile(
    r"\b(?:HTTP(?:/[\d.]+)?\s*|status(?:\s+code)?\s*[:=]?\s*|error\s+code\s*[:=]?\s*)(401|403|404|429|5\d\d)\b",
    re.IGNORECASE,
)


def classify_dce_error(message: str) -> ErrorCode:
    """Return a stable code from sanitized DCE stdout/stderr."""
    match = _HTTP_CODE.search(message)
    if match:
        status = int(match.group(1))
        if status == 401:
            return ErrorCode.AUTH
        if status == 403:
            return ErrorCode.FORBIDDEN
        if status == 404:
            return ErrorCode.NOT_FOUND
        if status == 429:
            return ErrorCode.RATE
        return ErrorCode.DCE

    patterns = (
        (r"\b(?:unauthorized|authentication failed|invalid token)\b", ErrorCode.AUTH),
        (r"\b(?:forbidden|missing access|missing permissions)\b", ErrorCode.FORBIDDEN),
        (r"\b(?:not found|unknown channel|unknown guild)\b", ErrorCode.NOT_FOUND),
        (r"\b(?:rate limit|too many requests)\b", ErrorCode.RATE),
        (r"\b(?:connection|network|timed? out|timeout|dns)\b", ErrorCode.NET),
        (r"\b(?:internal server error|bad gateway|service unavailable)\b", ErrorCode.DCE),
        (r"\b(?:permission denied|access is denied|disk full|no space left)\b", ErrorCode.IO),
    )
    for pattern, code in patterns:
        if re.search(pattern, message, re.IGNORECASE):
            return code
    return ErrorCode.UNKNOWN
