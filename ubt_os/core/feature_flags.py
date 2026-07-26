"""Environment-backed rollout flags for incremental UBT OS migrations."""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
_FALSE_VALUES = frozenset({"0", "false", "no", "off"})


def env_flag(
    name: str,
    *,
    default: bool = False,
    environ: Mapping[str, str] | None = None,
) -> bool:
    """Read a boolean flag, falling back safely when the value is invalid."""
    source = os.environ if environ is None else environ
    raw = source.get(name)
    if raw is None:
        return default

    normalized = raw.strip().lower()
    if normalized in _TRUE_VALUES:
        return True
    if normalized in _FALSE_VALUES:
        return False
    return default


@dataclass(frozen=True, slots=True)
class FeatureFlags:
    """Phase 1 flags. Defaults preserve legacy features except insecure auth."""

    security_strict_auth: bool = True
    new_api: bool = False
    dashboard_bff: bool = False
    rls_enforced: bool = False
    encrypted_tokens_v2: bool = False
    tls_hsts: bool = False
    webhook_signature_v2: bool = False
    security_audit_v2: bool = False
    domain_v2: bool = False
    orchestrator_v3: bool = False
    project_brain_v4: bool = False
    content_v3: bool = False
    publication_v6: bool = False
    attribution_v7: bool = False
    telegram_v2: bool = False
    dashboard_v3: bool = False
    white_pilots_v9: bool = False
    expansion_v10: bool = False

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> FeatureFlags:
        return cls(
            security_strict_auth=env_flag(
                "SECURITY_STRICT_AUTH",
                default=True,
                environ=environ,
            ),
            new_api=env_flag("NEW_API_ENABLED", environ=environ),
            dashboard_bff=env_flag("DASHBOARD_BFF_ENABLED", environ=environ),
            rls_enforced=env_flag("RLS_ENFORCED", environ=environ),
            encrypted_tokens_v2=env_flag("ENCRYPTED_TOKENS_V2", environ=environ),
            tls_hsts=env_flag("TLS_HSTS_ENABLED", environ=environ),
            webhook_signature_v2=env_flag(
                "WEBHOOK_SIGNATURE_V2",
                environ=environ,
            ),
            security_audit_v2=env_flag(
                "SECURITY_AUDIT_V2",
                environ=environ,
            ),
            domain_v2=env_flag("DOMAIN_V2", environ=environ),
            orchestrator_v3=env_flag("ORCHESTRATOR_V3", environ=environ),
            project_brain_v4=env_flag("PROJECT_BRAIN_V4", environ=environ),
            content_v3=env_flag("CONTENT_V3", environ=environ),
            publication_v6=env_flag("PUBLICATION_V6", environ=environ),
            attribution_v7=env_flag("ATTRIBUTION_V7", environ=environ),
            telegram_v2=env_flag("TELEGRAM_V2", environ=environ),
            dashboard_v3=env_flag("DASHBOARD_V3", environ=environ),
            white_pilots_v9=env_flag("WHITE_PILOTS_V9", environ=environ),
            expansion_v10=env_flag("EXPANSION_V10", environ=environ),
        )
