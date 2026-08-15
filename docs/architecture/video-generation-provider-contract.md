# VideoGenerationProvider Contract

Status: **PROPOSED CORE CONTRACT — NO REAL ADAPTER AUTHORIZED**

The video-generation core must not depend on Higgsfield, OpenAI, fal, a model
host, an aggregator, or a self-hosted engine. Each service is connected by a
separate adapter implementing this contract.

## 1. Canonical operations

```text
get_capabilities()
validate_request(request)
estimate_cost(request)
create_job(request, idempotency_key)
get_status(provider_job_id)
normalize_webhook(headers, body)
fetch_result(provider_job_id)
cancel_job(provider_job_id)          # optional capability
health()
```

Polling and webhook delivery must produce the same canonical
`VideoJobObservation`. A provider callback cannot bypass signature, replay,
project, job, policy, or moderation checks.

## 2. Request contract

`VideoGenerationRequest` contains:

- canonical job, workspace, project, subproject, blueprint, and revision IDs;
- operation: text-to-video, image-to-video, video-to-video, extend, restyle,
  or template render;
- prompt and negative prompt references;
- input artifact references with hashes and media types;
- requested output container and video/audio codecs;
- width, height, aspect ratio, frame rate, and resolution class;
- requested duration in milliseconds;
- model selector expressed as a capability/profile, not a provider enum;
- deterministic seed when supported;
- generation parameters as a bounded typed map with schema version;
- moderation/risk class and policy version;
- maximum cost as integer minor units plus `CurrencyCode`;
- deadline, polling policy, and callback reference;
- idempotency key and trace ID.

Unknown arbitrary provider parameters are rejected by the core. An adapter may
support an adapter-specific extension only through a versioned typed schema
declared in its capability snapshot.

## 3. Capability contract

`VideoProviderCapabilities` contains:

- adapter and capability schema versions;
- supported operations;
- models and model revisions;
- input/output formats and codecs;
- supported width/height, aspect ratios, resolution classes, and frame rates;
- minimum/maximum duration;
- audio generation/support;
- polling and webhook support;
- cancellation support;
- seed/determinism support;
- moderation behavior and result availability;
- concurrency, queue, request-size, rate, and daily limits;
- cost estimation precision and supported currencies;
- artifact retention duration;
- health and maturity: `EXPERIMENTAL`, `CANARY`, `STABLE`, `DEGRADED`,
  `DISABLED`;
- captured timestamp and expiry/revalidation timestamp.

Capabilities are snapshotted with the job. A later provider change must not
rewrite the historical job contract.

## 4. Job and status contract

`VideoJobHandle` contains:

- canonical job ID;
- adapter key and adapter version;
- provider job ID;
- normalized state;
- accepted timestamp;
- next recommended poll timestamp;
- capability snapshot ID;
- estimated cost/currency;
- sanitized provider reference.

Normalized states:

```text
created
submitted
queued
running
moderation_pending
succeeded
failed_retryable
failed_terminal
rejected
cancel_pending
cancelled
expired
unknown
```

A submission/remote job ID is never treated as a completed artifact. Only
`succeeded` plus a validated `VideoArtifact` may complete the canonical job.

## 5. Polling and webhook

- Polling uses bounded exponential backoff, provider hints, jitter, deadline,
  and a maximum attempt count.
- Webhooks require adapter verification, replay protection, body limits, and
  a known provider job mapping.
- Out-of-order observations do not move the canonical state backward.
- Duplicate observations are idempotent.
- Polling remains a reconciliation fallback when webhook delivery is delayed
  or unsupported.
- A webhook never executes publication or another side effect directly.

## 6. Result and file contract

`VideoArtifact` contains:

- canonical artifact ID and provider job ID;
- temporary source reference;
- validated content type and container/codec;
- width, height, frame rate, duration, and byte size;
- checksum;
- audio presence and basic stream metadata;
- moderation status;
- created/expiry timestamps;
- provider metadata allowlist;
- canonical storage state and final server-owned storage reference.

The adapter result is not complete until the file passes size/type/checksum
validation. A temporary provider URL is not the canonical storage location.
The core must be able to replace an expired provider URL without rewriting
lineage.

## 7. Money and limits

Every estimate and final charge uses:

- integer minor units;
- `CurrencyCode`;
- pricing unit and quantity;
- estimate/final/unknown precision;
- captured timestamp;
- optional exchange-rate snapshot reference only when conversion was actually
  performed.

The router cannot compare providers across currencies without a confirmed
exchange-rate snapshot. Missing cost data remains explicit.

Hard limits include:

- maximum cost per job;
- workspace/project daily and monthly envelopes;
- maximum attempts and total wall time;
- provider concurrency and rate limits;
- input/output size and duration;
- allowed model and operation;
- moderation/risk restrictions.

Limit refusal happens before submission where possible and never silently
falls through to a more expensive adapter.

## 8. Errors and retry

`VideoProviderError` contains:

- normalized category;
- retryability;
- safe message;
- provider status/code allowlist;
- retry-after timestamp when known;
- attempt and trace IDs;
- provider job ID when already allocated;
- whether cost may have been incurred;
- whether reconciliation is required.

Categories:

```text
invalid_request
unsupported_capability
authentication
authorization
quota
rate_limited
moderation_rejected
provider_unavailable
timeout
transport
invalid_response
artifact_unavailable
artifact_invalid
cost_limit
cancel_conflict
unknown
```

Credentials, request signatures, raw provider bodies, and private URLs never
enter the error contract. Retry is allowed only for normalized retryable
categories and must preserve the same remote idempotency key.

## 9. Moderation

`ModerationStatus` is:

```text
not_requested
pending
passed
rejected
needs_review
unknown
```

Provider moderation does not replace UBT OS policy/compliance. Either layer
may block the artifact. Unknown or pending moderation cannot be presented as
approved for a policy that requires moderation evidence.

## 10. Quality, speed, and cost observations

Each completed or terminal job emits `VideoProviderObservation`:

- adapter/model/revision and capability snapshot;
- queue, generation, download, validation, and total latency;
- requested versus delivered duration/resolution/format;
- estimate and final cost/currency;
- retry and polling counts;
- webhook delay when applicable;
- moderation result;
- artifact validation result;
- technical quality metrics where deterministic;
- bounded human quality score and rubric when reviewed;
- success/failure category;
- timestamp and test/canary/production evidence level.

Routing decisions use comparable normalized observations with minimum sample
and freshness rules. A single successful fixture cannot promote an adapter to
`STABLE`.

## 11. Adapter and registry rules

- Each provider lives in a separate adapter module.
- The closed registry maps an allowlisted adapter key to a factory.
- Browser input and LLM output cannot choose a Python module/class.
- Adapter credentials are secret references injected server-side.
- Importing legacy Higgsfield code does not register it automatically.
- Routing policy is separate from every adapter.
- Fallback requires compatibility, remaining budget, policy permission, and a
  recorded reason.
- Test fakes cannot appear in a non-test registry.
- Disabling or removing an adapter preserves canonical history.

## 12. Required conformance suite

Every fake and real adapter must pass:

1. capability normalization;
2. request validation and unsupported operation;
3. idempotent job creation;
4. asynchronous accepted response;
5. polling progression and backoff;
6. verified webhook and replay rejection;
7. out-of-order and duplicate observation handling;
8. successful validated artifact;
9. malformed/expired/oversized artifact;
10. formats, resolutions, duration, and model parameters;
11. estimated and final cost/currency;
12. quota, rate limit, timeout, and provider outage;
13. retryable versus terminal error;
14. moderation pending/pass/reject;
15. cancellation where supported;
16. secret and raw-response redaction;
17. restart/reconciliation with a stored provider job ID;
18. quality/speed/cost observation recording.

Real credentials and external calls belong only to the deferred Runtime track.

## 13. Repository E1 acceptance

- The typed contract and deterministic fake are implemented.
- Core handlers depend only on `VideoGenerationProvider`.
- No provider brand appears in core entities or public API schemas.
- Contract, money, moderation, retry, webhook, polling, and artifact tests pass.
- Legacy video behavior is mapped through an adapter boundary, not deleted.
- No adapter is reported `STABLE` without E3 evidence.
