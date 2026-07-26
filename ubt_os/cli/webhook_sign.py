"""Generate replay-safe webhook headers without exposing the HMAC secret."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Mapping

from ubt_os.core.security import (
    DEFAULT_MAX_REQUEST_BODY_BYTES,
    signed_webhook_headers,
)

_METHOD_PATTERN = re.compile(r"^[A-Z]{3,12}$")


class WebhookSignError(RuntimeError):
    """A sanitized command error."""


def signature_output(
    method: str,
    target: str,
    raw_body: bytes,
    *,
    environ: Mapping[str, str] | None = None,
) -> dict[str, str]:
    source = os.environ if environ is None else environ
    secret = source.get("WEBHOOK_SECRET", "")
    normalized_method = method.strip().upper()
    if not secret:
        raise WebhookSignError("WEBHOOK_SECRET is required")
    if _METHOD_PATTERN.fullmatch(normalized_method) is None:
        raise WebhookSignError("HTTP method is invalid")
    if (
        not target.startswith("/")
        or target.startswith("//")
        or "#" in target
        or "\r" in target
        or "\n" in target
        or len(target) > 4096
    ):
        raise WebhookSignError("Request target must be a safe absolute path")
    if len(raw_body) > DEFAULT_MAX_REQUEST_BODY_BYTES:
        raise WebhookSignError("Request body exceeds the signing limit")
    return signed_webhook_headers(
        secret,
        raw_body,
        method=normalized_method,
        target=target,
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sign one HTTP request body read from stdin",
    )
    parser.add_argument("--method", required=True)
    parser.add_argument(
        "--target",
        required=True,
        help="Path and exact query string, for example /run/nutra?source=n8n",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if sys.stdin.isatty():
            raise WebhookSignError("Request body must be piped through stdin")
        raw_body = sys.stdin.buffer.read(DEFAULT_MAX_REQUEST_BODY_BYTES + 1)
        headers = signature_output(args.method, args.target, raw_body)
        print(json.dumps(headers, separators=(",", ":"), sort_keys=True))
        return 0
    except WebhookSignError as exc:
        print(f"webhook signing failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
