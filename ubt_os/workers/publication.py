"""Worker единого Publication Service с подтверждаемой публикацией."""
from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID, uuid5

from ubt_os.services.publication_adapters import (
    NormalizedPublicationError,
    PublicationAdapter,
    PublicationAdapterRegistry,
    PublicationResult,
)

_EVENT_NAMESPACE = UUID("a38835a7-7b64-4f76-8f9c-bcb5bd0e574a")
_ERROR_CODE = re.compile(r"^[a-z][a-z0-9_.-]{1,99}$")
AlertSender = Callable[[str], Awaitable[None]]


async def ignore_publication_alert(_message: str) -> None:
    """No-op sender; durable alerts still remain in PostgreSQL."""


class PublicationWorker:
    """Claims one durable job and never infers publication from a request ID."""

    def __init__(
        self,
        *,
        worker_id: str,
        store: Any,
        adapters: PublicationAdapterRegistry,
        lease_seconds: int = 60,
        alert_sender: AlertSender = ignore_publication_alert,
    ) -> None:
        if not worker_id.strip():
            raise ValueError("worker_id must not be blank")
        if not 5 <= lease_seconds <= 3600:
            raise ValueError("lease_seconds must be between 5 and 3600")
        self.worker_id = worker_id.strip()
        self.store = store
        self.adapters = adapters
        self.lease_seconds = lease_seconds
        self.alert_sender = alert_sender

    async def run_once(self, *, trace_id: str) -> bool:
        job = await self.store.claim(
            worker_id=self.worker_id,
            lease_seconds=self.lease_seconds,
            trace_id=trace_id,
        )
        if job is None:
            return False

        generic_job_id = UUID(str(job["id"]))
        lease_token = UUID(str(job["lease_token"]))
        attempt_no = int(job["attempts_count"])
        delivery: dict[str, Any] | None = None
        adapter: PublicationAdapter | None = None
        stage = "validate"
        try:
            loaded_delivery: dict[str, Any] = await self.store.delivery(
                generic_job_id=generic_job_id,
                trace_id=trace_id,
            )
            delivery = loaded_delivery
            publication = self._mapping(loaded_delivery, "publication")
            connection = self._mapping(loaded_delivery, "connection")
            publication_id = UUID(str(publication["id"]))
            adapter = self.adapters.resolve(str(connection["adapter_key"]))
            remote_request_id = publication.get("remote_request_id")
            if remote_request_id:
                stage = "poll"
                result = await adapter.fetch_status(
                    loaded_delivery,
                    str(remote_request_id),
                )
            else:
                if not await adapter.validate_connection(connection):
                    raise ConnectionError("Publication connection validation failed")
                capabilities = await adapter.fetch_capabilities(connection)
                if not capabilities.idempotent_publish:
                    raise RuntimeError("Adapter does not guarantee idempotent publish")
                stage = "submit"
                result = await adapter.publish(loaded_delivery)
            await self._persist_result(
                result=result,
                stage=stage,
                publication_id=publication_id,
                generic_job_id=generic_job_id,
                lease_token=lease_token,
                attempt_no=attempt_no,
                trace_id=trace_id,
            )
        except Exception as exc:
            await self._persist_failure(
                error=exc,
                adapter=adapter,
                delivery=delivery,
                stage=stage,
                generic_job_id=generic_job_id,
                lease_token=lease_token,
                attempt_no=attempt_no,
                trace_id=trace_id,
            )
        return True

    @staticmethod
    def _mapping(value: dict[str, Any], key: str) -> dict[str, Any]:
        selected = value.get(key)
        if not isinstance(selected, dict):
            raise ValueError(f"Publication delivery {key} is invalid")
        return selected

    def _event_id(
        self,
        kind: str,
        generic_job_id: UUID,
        attempt_no: int,
    ) -> UUID:
        return uuid5(
            _EVENT_NAMESPACE,
            f"{kind}\0{generic_job_id}\0{attempt_no}",
        )

    async def _persist_result(
        self,
        *,
        result: PublicationResult,
        stage: str,
        publication_id: UUID,
        generic_job_id: UUID,
        lease_token: UUID,
        attempt_no: int,
        trace_id: str,
    ) -> None:
        attempt_id = self._event_id("attempt", generic_job_id, attempt_no)
        if result.status == "pending":
            assert result.remote_request_id is not None
            await self.store.defer(
                attempt_id=attempt_id,
                publication_id=publication_id,
                generic_job_id=generic_job_id,
                lease_token=lease_token,
                worker_id=self.worker_id,
                stage=stage,
                remote_request_id=result.remote_request_id,
                response_snapshot=result.response_snapshot,
                poll_seconds=result.poll_after_seconds,
                trace_id=trace_id,
            )
            return
        if result.status == "confirmed":
            assert result.platform_post_id is not None
            await self.store.confirm(
                attempt_id=attempt_id,
                platform_post_row_id=self._event_id(
                    "platform-post",
                    generic_job_id,
                    attempt_no,
                ),
                publication_id=publication_id,
                generic_job_id=generic_job_id,
                lease_token=lease_token,
                worker_id=self.worker_id,
                stage=stage,
                platform_post_id=result.platform_post_id,
                post_url=result.post_url,
                response_snapshot=result.response_snapshot,
                trace_id=trace_id,
            )
            return
        raise RuntimeError("Adapter returned a failed result without an exception")

    async def _persist_failure(
        self,
        *,
        error: Exception,
        adapter: PublicationAdapter | None,
        delivery: dict[str, Any] | None,
        stage: str,
        generic_job_id: UUID,
        lease_token: UUID,
        attempt_no: int,
        trace_id: str,
    ) -> None:
        if delivery is None:
            raise error
        publication = self._mapping(delivery, "publication")
        normalized = self._normalize_error(adapter, error)
        result = await self.store.fail(
            attempt_id=self._event_id("attempt", generic_job_id, attempt_no),
            publication_id=UUID(str(publication["id"])),
            generic_job_id=generic_job_id,
            lease_token=lease_token,
            worker_id=self.worker_id,
            stage=stage,
            error_code=normalized.code,
            error_summary=normalized.summary,
            safe_to_retry=normalized.safe_to_retry,
            response_snapshot=normalized.response_snapshot,
            trace_id=trace_id,
        )
        account = self._mapping(delivery, "account")
        next_failures = int(account.get("consecutive_failures") or 0) + 1
        threshold = int(account.get("auto_pause_threshold") or 3)
        if next_failures >= threshold:
            await self.alert_sender(
                "UBT OS: аккаунт публикации автоматически поставлен на паузу "
                f"после {next_failures} ошибок; job={publication['id']}, "
                f"state={result.get('state', 'unknown')}."
            )

    @staticmethod
    def _normalize_error(
        adapter: PublicationAdapter | None,
        error: Exception,
    ) -> NormalizedPublicationError:
        if adapter is not None:
            try:
                return adapter.normalize_error(error)
            except Exception:
                pass
        code = "adapter_not_registered" if isinstance(error, LookupError) else "publication_worker_error"
        if _ERROR_CODE.fullmatch(code) is None:
            code = "publication_worker_error"
        return NormalizedPublicationError(
            code=code,
            summary=str(error),
            safe_to_retry=not isinstance(error, (LookupError, ValueError)),
            response_snapshot={"exception_type": type(error).__name__[:100]},
        )
