# R1 legacy adapter inventory

This compact inventory prevents legacy provider-shaped names from becoming new
Core contracts. Existing runtime adapters remain unchanged and are not runtime
evidence for R1.

| Legacy surface | Current location | R1 disposition |
|---|---|---|
| Higgsfield queue/worker | `ubt_os/pipelines/higgsfield_queue.py`, `higgsfield_worker.py` | Keep behind a future `MediaPort` adapter; no Core import. |
| Publer publisher | `ubt_os/agents/publer_publisher.py` | Keep behind a future publication adapter; no Core import. |
| Telegram bot service | `ubt_os/services/telegram_bot.py` | Keep behind a future `MessagingPort` adapter; runtime deferred. |
| Affiliate attribution adapters | `ubt_os/services/attribution_adapters.py` | Keep behind Source Adapter contracts; provider credentials/runtime deferred. |
| Redis pipeline locks | `ubt_os/core/pipeline_lock.py` | Retain legacy runtime implementation; Core ports remain queue/vendor neutral. |

No legacy name is a mandatory provider choice for R1. This list must be updated
when a Core milestone introduces a new adapter boundary.
