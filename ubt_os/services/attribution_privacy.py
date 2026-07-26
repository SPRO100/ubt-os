"""Privacy-preserving identifiers for the Phase 7 tracking boundary."""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import re
from datetime import UTC, datetime
from urllib.parse import urlsplit

from ubt_os.api.settings import AttributionPrivacySettings

_BOT_MARKERS = re.compile(
    r"(bot|crawler|spider|slurp|preview|headless|curl|wget|python-requests)",
    re.IGNORECASE,
)


class AttributionPrivacy:
    """Convert sensitive tracking inputs to scoped, non-reversible HMACs."""

    def __init__(self, settings: AttributionPrivacySettings) -> None:
        self._settings = settings
        self._key = settings.hash_key.encode("utf-8")

    def _digest(self, namespace: str, *parts: str) -> str:
        material = "\0".join((namespace, *parts)).encode("utf-8")
        return hmac.new(self._key, material, hashlib.sha256).hexdigest()

    def fingerprint(
        self,
        client_address: str,
        user_agent: str,
        *,
        occurred_at: datetime,
    ) -> str:
        day = occurred_at.astimezone(UTC).date().isoformat()
        return self._digest(
            "fingerprint-v1",
            day,
            client_address.strip().lower(),
            user_agent.strip().lower(),
        )

    def attribution_key(self, value: str) -> str:
        return self._digest("attribution-key-v1", value.strip())

    def contact_reference(self, value: str) -> str:
        return self._digest("contact-reference-v1", value.strip().lower())

    def keyword(self, value: str) -> str:
        return self._digest("keyword-v1", value.strip().lower())

    def usage_source_reference(self, value: str) -> str:
        """Hash a metering source reference without retaining the raw value."""
        return self._digest("usage-source-reference-v1", value.strip())

    def dedupe_key(
        self,
        hostname: str,
        slug: str,
        request_key: str,
    ) -> str:
        return self._digest(
            "click-dedupe-v1",
            hostname.strip().lower(),
            slug.strip().lower(),
            request_key.strip(),
        )

    def client_address(
        self,
        peer_address: str | None,
        forwarded_for: str | None,
    ) -> str:
        candidate = peer_address or "unavailable"
        if self._settings.trust_proxy_headers and forwarded_for:
            candidate = forwarded_for.split(",", 1)[0].strip()
        try:
            return ipaddress.ip_address(candidate).compressed
        except ValueError:
            return "unavailable"

    def is_internal(self, client_address: str) -> bool:
        try:
            address = ipaddress.ip_address(client_address)
        except ValueError:
            return False
        return any(address in network for network in self._settings.internal_networks)

    @staticmethod
    def is_bot(user_agent: str) -> bool:
        return not user_agent.strip() or bool(_BOT_MARKERS.search(user_agent))

    @staticmethod
    def agent_family(user_agent: str) -> str:
        normalized = user_agent.lower()
        if AttributionPrivacy.is_bot(user_agent):
            return "bot_or_automation"
        for marker, family in (
            ("edg/", "edge"),
            ("chrome/", "chrome"),
            ("firefox/", "firefox"),
            ("safari/", "safari"),
        ):
            if marker in normalized:
                return family
        return "other"

    @staticmethod
    def address_family(client_address: str) -> str:
        try:
            return f"ipv{ipaddress.ip_address(client_address).version}"
        except ValueError:
            return "unknown"

    @staticmethod
    def referrer_origin(referrer: str | None) -> str | None:
        if not referrer:
            return None
        parsed = urlsplit(referrer)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return None
        port = f":{parsed.port}" if parsed.port else ""
        return f"{parsed.scheme}://{parsed.hostname.lower()}{port}"
