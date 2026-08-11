/**
 * Content & Calendar -- the durable Publication Calendar Core (master
 * schedules + Account Edition overrides/copies; `publication_calendar_
 * contracts.py` / `routers/publication_calendar.py` / migration 34, PR #155,
 * completed by PR #158's contract-completeness fix).
 *
 * This is a distinct route family and a distinct screen from the legacy
 * `ContentPipeline.jsx` "Контент и календарь" section (`control-surfaces/
 * calendar`). That file, its binding, and its data key are not imported,
 * called, or reused anywhere in this file -- PR #155 itself documents the
 * legacy binding as non-authoritative pending a separate, owner-approved
 * migration, and this section does not perform that migration.
 *
 * No worker, provider, platform, or Telegram call happens anywhere in this
 * file or in what it calls -- migration 34 has none either (`publication_
 * calendar.py`'s own module docstring: "never starts a worker, calls a
 * provider, or marks a scheduled row as published"). `scheduled` is never
 * rendered as `published`: the six-value state machine renders each value
 * with its own distinct label, and `published` additionally requires a real
 * `publication.platform_post_id` on the same row before this component will
 * ever show it as published -- `state === "published"` alone is not enough
 * (see `isConfirmedPublished` below).
 *
 * Four mutations are wired: creating a master schedule entry, creating an
 * Account Edition override under an existing master, and the lifecycle
 * transitions `approved`/`scheduled`/`paused`/`failed` (`CalendarRowActions`
 * below). `expected_version` for the transition's optimistic lock is
 * `item.version` -- PR #158 added a server-owned `version` to every read item
 * (`CalendarReadItem.version`, required by the typed contract), closing the
 * gap the previous round of this section documented. `published` is still
 * never offered: PR #158 makes the server unconditionally refuse that target
 * state (`calendar_platform_receipt_required` -- publishing requires a
 * trusted platform receipt no dashboard mutation can supply), so there is
 * nothing here that could ever succeed by offering it, and this component
 * does not.
 */
import { useEffect, useRef, useState } from 'react'
import { DataState } from '../contracts'
import { Envelope } from '../states'
import { Card, Empty, Field } from '../ui'

const STATE_LABELS = Object.freeze({
  planned: 'Запланировано',
  approved: 'Одобрено',
  scheduled: 'Ожидает публикации',
  paused: 'Приостановлено',
  published: 'Опубликовано',
  failed: 'Ошибка',
})

const STATE_TONE = Object.freeze({
  published: 'ok',
  failed: 'danger',
  paused: 'warn',
  scheduled: 'warn',
  approved: 'warn',
})

// The real migration only ever produces fold_0/fold_1/not_applicable
// (`validate_local_time` in `services/publication_calendar.py` rejects a
// nonexistent local time as a 422 at write time instead of storing a
// "rejected" resolution) -- `rejected` is kept here only so this component
// never shows a raw enum value if a future migration adds it, not because
// today's read data can produce it.
const DST_LABELS = Object.freeze({
  not_applicable: 'Не требуется',
  fold_0: 'Первое повторение (fold 0)',
  fold_1: 'Второе повторение (fold 1)',
  rejected: 'Отклонено (несуществующее локальное время)',
})

/** State is never color-only: the pill's tone is decorative, the text (`STATE_LABELS`) says what the state actually is (WCAG 1.4.1). */
function StatePill({ state }) {
  const tone = STATE_TONE[state]
  return <span className={`v4-pill${tone ? ` v4-pill--${tone}` : ''}`}>{STATE_LABELS[state] || state}</span>
}

/**
 * `published` is trusted only when the same row also carries a real
 * `publication.platform_post_id`. Migration 34's CHECK constraint requires
 * this at write time, but this component does not take that on faith from a
 * nested field it did not itself validate -- if the two ever disagree, that
 * is a data-integrity anomaly to show honestly, never a green success.
 */
function isConfirmedPublished(data) {
  return data.state === 'published' && Boolean(data.publication && data.publication.platform_post_id)
}

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

/**
 * Shared validation/outcome banner for both create forms below -- same
 * shape as `MediaOperations.jsx`'s `CreateOperationForm` accessibility
 * conventions: a named validation message only after an attempted submit, a
 * distinct busy line, and three non-overlapping, honest outcomes
 * (succeeded/conflict/failed). `conflict` (this migration's 409, or a 422
 * with no more specific code -- see the client method's own comment) is
 * informational, not a hard failure: it means nothing new was created
 * because something already occupies that slot or idempotency key, not that
 * the request itself was malformed.
 */
function MutationFeedback({ busy, attemptedSubmit, problems, outcome, outcomeRef, validationRef, entityLabel }) {
  return (
    <>
      {attemptedSubmit && problems.length > 0 ? (
        <p className="v4-row__meta" role="alert" tabIndex={-1} ref={validationRef} data-validation="incomplete">
          Заполните или исправьте: {problems.join(', ')}.
        </p>
      ) : null}
      {busy ? (
        <p className="v4-row__meta" role="status" aria-live="polite">
          Отправка…
        </p>
      ) : null}
      {outcome && outcome.state === 'succeeded' ? (
        <p className="v4-row__meta" role="status" aria-live="polite" tabIndex={-1} ref={outcomeRef} data-outcome="succeeded">
          {entityLabel} создан{entityLabel === 'Override' ? '' : 'а'}: {outcome.entryId || '—'}. Появится в расписании ниже.
        </p>
      ) : null}
      {outcome && outcome.state === 'conflict' ? (
        <p className="v4-row__meta" role="status" aria-live="polite" tabIndex={-1} ref={outcomeRef} data-outcome="conflict">
          Конфликт: слот или ключ идемпотентности уже заняты — новая запись не создана. <code>{outcome.reason}</code>
        </p>
      ) : null}
      {outcome && outcome.state === 'failed' ? (
        <p className="v4-row__meta" role="alert" tabIndex={-1} ref={outcomeRef} data-outcome="failed">
          Не удалось создать запись: <code>{outcome.reason}</code>
        </p>
      ) : null}
    </>
  )
}

// Labels are distinct from OVERRIDE_FIELD_LABELS below even where the two
// forms share a concept (content lineage ref, local time, timezone) -- both
// forms render on screen at once, so an identical visible label on two
// different fields would give them the same accessible name and make them
// indistinguishable to a screen reader (WCAG 2.5.3 is about a label matching
// its own accessible name, but two different controls sharing one name is
// its own, separate honesty problem this avoids).
const MASTER_FIELD_LABELS = Object.freeze({
  contentLineageRef: 'Ссылка на content lineage мастер-записи',
  desiredLocalAt: 'Дата и время мастер-записи (местные)',
  timezone: 'Часовой пояс мастер-записи (IANA)',
})

/**
 * This form only builds the domain payload (`onCreate` receives exactly the
 * fields the operator typed, nothing else) -- `V4Root.jsx`'s handler adds
 * the client-generated `master_id` (`CalendarMasterCreate.master_id: UUID`
 * requires the caller to supply it, unlike every other create in this
 * codebase where the server assigns the id) and the idempotency key, the
 * same separation `createMediaOperation` already uses. `desiredLocalAt`
 * comes straight from an `<input type="datetime-local">`, which is
 * timezone-naive by construction -- the server rejects an offset/`Z`-suffixed
 * value, so this form performs no timezone conversion of its own before
 * sending it.
 */
function MasterCreateForm({ onCreate, busy, outcome }) {
  const [contentLineageRef, setContentLineageRef] = useState('')
  const [desiredLocalAt, setDesiredLocalAt] = useState('')
  const [timezone, setTimezone] = useState('')
  const [dstFold, setDstFold] = useState('')
  const [subprojectId, setSubprojectId] = useState('')
  const [policyVersionId, setPolicyVersionId] = useState('')
  const [attemptedSubmit, setAttemptedSubmit] = useState(false)
  const [invalidSubmitCount, setInvalidSubmitCount] = useState(0)
  const outcomeRef = useRef(null)
  const validationRef = useRef(null)

  useEffect(() => {
    if (outcome && outcome.state !== 'sending') outcomeRef.current?.focus()
  }, [outcome])
  useEffect(() => {
    if (invalidSubmitCount > 0) validationRef.current?.focus()
  }, [invalidSubmitCount])

  if (!onCreate) return null

  function missingFields() {
    const problems = []
    if (!contentLineageRef.trim()) problems.push(MASTER_FIELD_LABELS.contentLineageRef)
    if (!desiredLocalAt.trim()) problems.push(MASTER_FIELD_LABELS.desiredLocalAt)
    if (!timezone.trim()) problems.push(MASTER_FIELD_LABELS.timezone)
    return problems
  }

  const problems = missingFields()

  return (
    <form
      aria-busy={busy ? 'true' : 'false'}
      onSubmit={event => {
        event.preventDefault()
        setAttemptedSubmit(true)
        if (busy || !onCreate) return
        if (problems.length) {
          setInvalidSubmitCount(count => count + 1)
          return
        }
        onCreate({
          contentLineageRef: contentLineageRef.trim(),
          desiredLocalAt: desiredLocalAt.trim(),
          timezone: timezone.trim(),
          dstFold: dstFold === '' ? null : Number(dstFold),
          subprojectId: subprojectId.trim() || null,
          policyVersionId: policyVersionId.trim() || null,
        })
      }}
    >
      <div className="v4-thread__composer">
        <Field label="Ссылка на content lineage мастер-записи">
          <input
            className="v4-thread__input"
            type="text"
            value={contentLineageRef}
            onChange={event => setContentLineageRef(event.target.value)}
            placeholder="platform_variant:..."
            disabled={busy}
          />
        </Field>
      </div>
      <div className="v4-thread__composer">
        <Field label="Дата и время мастер-записи (местные)">
          <input
            className="v4-thread__input"
            type="datetime-local"
            value={desiredLocalAt}
            onChange={event => setDesiredLocalAt(event.target.value)}
            disabled={busy}
          />
        </Field>
        <Field label="Часовой пояс мастер-записи (IANA)">
          <input
            className="v4-thread__input"
            type="text"
            value={timezone}
            onChange={event => setTimezone(event.target.value)}
            placeholder="Europe/Moscow"
            disabled={busy}
          />
        </Field>
      </div>
      <div className="v4-thread__composer">
        <Field label="DST fold мастер-записи (только для неоднозначного времени)">
          <select className="v4-switcher" value={dstFold} onChange={event => setDstFold(event.target.value)} disabled={busy}>
            <option value="">Не указано</option>
            <option value="0">0</option>
            <option value="1">1</option>
          </select>
        </Field>
        <Field label="ID подпроекта (необязательно)">
          <input
            className="v4-thread__input"
            type="text"
            value={subprojectId}
            onChange={event => setSubprojectId(event.target.value)}
            disabled={busy}
          />
        </Field>
      </div>
      <div className="v4-thread__composer">
        <Field label="ID версии политики (необязательно)">
          <input
            className="v4-thread__input"
            type="text"
            value={policyVersionId}
            onChange={event => setPolicyVersionId(event.target.value)}
            disabled={busy}
          />
        </Field>
      </div>
      <div className="v4-thread__composer">
        <button type="submit" className="v4-thread__send" disabled={busy || problems.length > 0} aria-busy={busy ? 'true' : 'false'}>
          Создать мастер-запись
        </button>
      </div>
      <MutationFeedback
        busy={busy}
        attemptedSubmit={attemptedSubmit}
        problems={problems}
        outcome={outcome}
        outcomeRef={outcomeRef}
        validationRef={validationRef}
        entityLabel="Мастер-запись"
      />
    </form>
  )
}

const OVERRIDE_FIELD_LABELS = Object.freeze({
  masterId: 'Мастер-запись',
  accountId: 'ID аккаунта',
  accountEditionId: 'ID Account Edition',
  contentLineageRef: 'Ссылка на content lineage override',
  desiredLocalAt: 'Дата и время override (местные)',
  timezone: 'Часовой пояс override (IANA)',
})

/**
 * `accountId`/`accountEditionId` must reference existing `fleet_accounts`/
 * `account_editions` rows already inside this project -- the server rejects
 * an out-of-scope id. This form does not look either up first (no read
 * endpoint for either is bound here); the operator supplies both directly,
 * the same established pattern as every free-typed id field in
 * `MediaOperations.jsx`'s uniqualize form. A light client-side UUID-shape
 * check catches an obvious typo before submission without pretending to
 * validate that the id actually exists.
 */
function OverrideCreateForm({ onCreate, busy, outcome, masters, mastersKnown }) {
  const [masterId, setMasterId] = useState('')
  const [accountId, setAccountId] = useState('')
  const [accountEditionId, setAccountEditionId] = useState('')
  const [contentLineageRef, setContentLineageRef] = useState('')
  const [desiredLocalAt, setDesiredLocalAt] = useState('')
  const [timezone, setTimezone] = useState('')
  const [dstFold, setDstFold] = useState('')
  const [attemptedSubmit, setAttemptedSubmit] = useState(false)
  const [invalidSubmitCount, setInvalidSubmitCount] = useState(0)
  const outcomeRef = useRef(null)
  const validationRef = useRef(null)

  useEffect(() => {
    if (outcome && outcome.state !== 'sending') outcomeRef.current?.focus()
  }, [outcome])
  useEffect(() => {
    if (invalidSubmitCount > 0) validationRef.current?.focus()
  }, [invalidSubmitCount])

  if (!onCreate) return null

  function missingOrInvalidFields() {
    const problems = []
    if (!masterId) problems.push(OVERRIDE_FIELD_LABELS.masterId)
    if (!accountId.trim() || !UUID_PATTERN.test(accountId.trim())) {
      problems.push(`${OVERRIDE_FIELD_LABELS.accountId} (нужен UUID)`)
    }
    if (!accountEditionId.trim() || !UUID_PATTERN.test(accountEditionId.trim())) {
      problems.push(`${OVERRIDE_FIELD_LABELS.accountEditionId} (нужен UUID)`)
    }
    if (!contentLineageRef.trim()) problems.push(OVERRIDE_FIELD_LABELS.contentLineageRef)
    if (!desiredLocalAt.trim()) problems.push(OVERRIDE_FIELD_LABELS.desiredLocalAt)
    if (!timezone.trim()) problems.push(OVERRIDE_FIELD_LABELS.timezone)
    return problems
  }

  const problems = missingOrInvalidFields()

  return (
    <form
      aria-busy={busy ? 'true' : 'false'}
      onSubmit={event => {
        event.preventDefault()
        setAttemptedSubmit(true)
        if (busy || !onCreate) return
        if (problems.length) {
          setInvalidSubmitCount(count => count + 1)
          return
        }
        onCreate({
          masterId,
          accountId: accountId.trim(),
          accountEditionId: accountEditionId.trim(),
          contentLineageRef: contentLineageRef.trim(),
          desiredLocalAt: desiredLocalAt.trim(),
          timezone: timezone.trim(),
          dstFold: dstFold === '' ? null : Number(dstFold),
        })
      }}
    >
      <div className="v4-thread__composer">
        <Field label="Мастер-запись">
          <select
            className="v4-switcher"
            value={masterId}
            onChange={event => {
              const nextId = event.target.value
              setMasterId(nextId)
              const selected = masters.find(item => item.entry_id === nextId)
              if (selected && !contentLineageRef) setContentLineageRef(selected.content_lineage_ref || '')
            }}
            disabled={busy || masters.length === 0}
          >
            <option value="">{masters.length ? 'Выберите мастер-запись' : 'Нет доступных мастер-записей'}</option>
            {masters.map(item => (
              <option key={item.entry_id} value={item.entry_id}>
                {item.content_lineage_ref || item.entry_id} ({STATE_LABELS[item.state] || item.state})
              </option>
            ))}
          </select>
        </Field>
      </div>
      {!mastersKnown ? (
        <p className="v4-row__meta">Список мастер-записей ещё не загружен.</p>
      ) : masters.length === 0 ? (
        <p className="v4-row__meta">Мастер-записей пока нет — создайте сначала мастер-запись выше.</p>
      ) : null}
      <div className="v4-thread__composer">
        <Field label="ID аккаунта">
          <input
            className="v4-thread__input"
            type="text"
            value={accountId}
            onChange={event => setAccountId(event.target.value)}
            disabled={busy}
          />
        </Field>
        <Field label="ID Account Edition">
          <input
            className="v4-thread__input"
            type="text"
            value={accountEditionId}
            onChange={event => setAccountEditionId(event.target.value)}
            disabled={busy}
          />
        </Field>
      </div>
      <div className="v4-thread__composer">
        <Field label="Ссылка на content lineage override">
          <input
            className="v4-thread__input"
            type="text"
            value={contentLineageRef}
            onChange={event => setContentLineageRef(event.target.value)}
            disabled={busy}
          />
        </Field>
      </div>
      <div className="v4-thread__composer">
        <Field label="Дата и время override (местные)">
          <input
            className="v4-thread__input"
            type="datetime-local"
            value={desiredLocalAt}
            onChange={event => setDesiredLocalAt(event.target.value)}
            disabled={busy}
          />
        </Field>
        <Field label="Часовой пояс override (IANA)">
          <input
            className="v4-thread__input"
            type="text"
            value={timezone}
            onChange={event => setTimezone(event.target.value)}
            placeholder="Europe/Moscow"
            disabled={busy}
          />
        </Field>
      </div>
      <div className="v4-thread__composer">
        <Field label="DST fold override (только для неоднозначного времени)">
          <select className="v4-switcher" value={dstFold} onChange={event => setDstFold(event.target.value)} disabled={busy}>
            <option value="">Не указано</option>
            <option value="0">0</option>
            <option value="1">1</option>
          </select>
        </Field>
      </div>
      <div className="v4-thread__composer">
        <button type="submit" className="v4-thread__send" disabled={busy || problems.length > 0} aria-busy={busy ? 'true' : 'false'}>
          Создать override
        </button>
      </div>
      <MutationFeedback
        busy={busy}
        attemptedSubmit={attemptedSubmit}
        problems={problems}
        outcome={outcome}
        outcomeRef={outcomeRef}
        validationRef={validationRef}
        entityLabel="Override"
      />
    </form>
  )
}

// Verb-phrase labels for the button that *initiates* a transition, distinct
// from STATE_LABELS above (which describe the state an entry is already in).
const TRANSITION_ACTION_LABELS = Object.freeze({
  approved: 'Одобрить',
  scheduled: 'Запланировать к публикации',
  paused: 'Приостановить',
  failed: 'Отметить как ошибку',
})

// Mirrors the server's own CALENDAR_TRANSITIONS map
// (services/publication_calendar.py, PR #158) with one deliberate
// difference: "published" is never offered here, for any source state.
// PR #158 makes the server reject target_state="published" unconditionally
// (calendar_platform_receipt_required, both at the route and the RPC layer)
// -- offering a button for it would only ever produce a guaranteed failure,
// and canonicalClient.js's publicationCalendarTransition() also refuses to
// even build that request. This is the one and only place the allowed
// button set is decided; every row reads it from here.
const ALLOWED_TRANSITIONS = Object.freeze({
  planned: ['approved', 'failed'],
  approved: ['scheduled', 'paused', 'failed'],
  scheduled: ['paused', 'failed'],
  paused: ['approved', 'scheduled', 'failed'],
  published: [],
  failed: [],
})

// PR #158 gives three calendar-specific conflicts real, distinct HTTP
// identity server-side (calendar_rpc_problem() in services/publication_
// calendar.py) -- all still arrive here as DataState.PARTIAL (409), so the
// UI must read `reason` to tell them apart. The exact server code is always
// shown verbatim in a <code> tag below; this only adds a short human gloss.
const CONFLICT_LABELS = Object.freeze({
  calendar_slot_conflict: 'Слот уже занят другой активной записью того же аккаунта.',
  calendar_idempotency_conflict: 'Ключ идемпотентности уже использован с другим запросом.',
  calendar_version_stale: 'Запись изменилась с момента чтения — обновляем актуальную версию.',
})

/**
 * Lifecycle transition controls for one row. `transitionOutcome` is a
 * single, section-wide slot (mirroring the create forms' own outcome
 * state) -- only the row whose `entry_id` matches it renders an outcome
 * banner or a per-button busy marker; every other row's buttons stay
 * disabled while any transition is in flight (`globallyBusy`), a
 * deliberately simple "one transition at a time" rule rather than tracking
 * a busy flag per row.
 *
 * `expected_version` is `item.version` -- the exact value this row was just
 * rendered with from the most recent read, never a client-incremented
 * guess. After every attempt (succeeded, conflict, or failed) the caller
 * re-reads the whole calendar unconditionally -- see `createCalendarTransition`
 * in V4Root.jsx -- so a `calendar_version_stale` conflict is resolved the
 * same way any other outcome is: the next read carries the entry's real
 * current version, ready for the next attempt.
 */
function CalendarRowActions({ item, onTransition, transitionOutcome }) {
  const [approvalId, setApprovalId] = useState('')
  const [errorCode, setErrorCode] = useState('')
  const [attemptedTarget, setAttemptedTarget] = useState(null)
  const [invalidSubmitCount, setInvalidSubmitCount] = useState(0)
  const outcomeRef = useRef(null)
  const validationRef = useRef(null)

  const data = item.data || {}
  const targets = ALLOWED_TRANSITIONS[data.state] || []
  const ownOutcome = transitionOutcome && transitionOutcome.entryId === item.entry_id ? transitionOutcome : null
  const globallyBusy = Boolean(transitionOutcome) && transitionOutcome.state === 'sending'
  const busy = Boolean(ownOutcome) && ownOutcome.state === 'sending'

  useEffect(() => {
    if (ownOutcome && ownOutcome.state !== 'sending') outcomeRef.current?.focus()
  }, [ownOutcome])
  useEffect(() => {
    if (invalidSubmitCount > 0) validationRef.current?.focus()
  }, [invalidSubmitCount])

  if (!onTransition || targets.length === 0) return null

  function problemsFor(target) {
    return target === 'approved' && !approvalId.trim() ? ['ID одобрения'] : []
  }

  function attempt(target) {
    // Defensive even though every button is already disabled while
    // globallyBusy: a rapid double click before React re-renders the
    // disabled attribute must not reach onTransition twice.
    if (globallyBusy || !onTransition) return
    const problems = problemsFor(target)
    setAttemptedTarget(target)
    if (problems.length) {
      setInvalidSubmitCount(count => count + 1)
      return
    }
    onTransition({
      entryId: item.entry_id,
      entryKind: item.entry_kind,
      targetState: target,
      version: item.version,
      approvalId: target === 'approved' ? approvalId.trim() : null,
      errorCode: target === 'failed' && errorCode.trim() ? errorCode.trim() : null,
    })
  }

  const activeProblems = attemptedTarget ? problemsFor(attemptedTarget) : []

  return (
    <div className="v4-thread__composer" aria-busy={busy ? 'true' : 'false'}>
      {targets.includes('approved') ? (
        <Field label={`ID одобрения (${item.entry_id})`}>
          <input
            className="v4-thread__input"
            type="text"
            value={approvalId}
            onChange={event => setApprovalId(event.target.value)}
            disabled={globallyBusy}
          />
        </Field>
      ) : null}
      {targets.includes('failed') ? (
        <Field label={`Код ошибки, необязательно (${item.entry_id})`}>
          <input
            className="v4-thread__input"
            type="text"
            value={errorCode}
            onChange={event => setErrorCode(event.target.value)}
            disabled={globallyBusy}
          />
        </Field>
      ) : null}
      <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap', alignItems: 'center' }}>
        {targets.map(target => (
          <button
            key={target}
            type="button"
            className="v4-thread__send"
            disabled={globallyBusy}
            aria-busy={busy && attemptedTarget === target ? 'true' : 'false'}
            onClick={() => attempt(target)}
          >
            {TRANSITION_ACTION_LABELS[target]}
          </button>
        ))}
      </div>
      {attemptedTarget && activeProblems.length > 0 ? (
        <p className="v4-row__meta" role="alert" tabIndex={-1} ref={validationRef} data-validation="incomplete">
          Заполните или исправьте: {activeProblems.join(', ')}.
        </p>
      ) : null}
      {busy ? (
        <p className="v4-row__meta" role="status" aria-live="polite">
          Отправка…
        </p>
      ) : null}
      {ownOutcome && ownOutcome.state === 'succeeded' ? (
        <p className="v4-row__meta" role="status" aria-live="polite" tabIndex={-1} ref={outcomeRef} data-outcome="succeeded">
          Переход выполнен, обновляем расписание…
        </p>
      ) : null}
      {ownOutcome && ownOutcome.state === 'conflict' ? (
        <p
          className="v4-row__meta"
          role="status"
          aria-live="polite"
          tabIndex={-1}
          ref={outcomeRef}
          data-outcome="conflict"
          data-reason={ownOutcome.reason}
        >
          {CONFLICT_LABELS[ownOutcome.reason] || 'Конфликт при переходе состояния.'} <code>{ownOutcome.reason}</code>
        </p>
      ) : null}
      {ownOutcome && ownOutcome.state === 'failed' ? (
        <p className="v4-row__meta" role="alert" tabIndex={-1} ref={outcomeRef} data-outcome="failed">
          Переход не выполнен: <code>{ownOutcome.reason}</code>
        </p>
      ) : null}
    </div>
  )
}

function CalendarRow({ item, onTransition, transitionOutcome }) {
  const data = item.data || {}
  const confirmed = isConfirmedPublished(data)
  const showsIntegrityAnomaly = data.state === 'published' && !confirmed
  return (
    <li className="v4-row" data-entry-kind={item.entry_kind} data-state={data.state}>
      <div style={{ display: 'grid', gap: '0.2rem', width: '100%' }}>
        <span className="v4-row__title">
          {item.entry_kind === 'master' ? 'Мастер-запись' : 'Account Edition'}: {(data.content_lineage && data.content_lineage.ref) || '—'}{' '}
          {showsIntegrityAnomaly ? <span className="v4-pill v4-pill--danger">Требует проверки</span> : <StatePill state={data.state} />}
        </span>
        {item.entry_kind === 'edition' ? (
          <span className="v4-row__meta">
            Аккаунт: {data.account_id || '—'} · Account Edition: {data.account_edition_ref || '—'} · Мастер: {data.master_entry_id || '—'}
          </span>
        ) : null}
        <span className="v4-row__meta">
          По МСК: <strong>{data.owner_moscow_datetime || '—'}</strong> · местное: {data.local_datetime || '—'} ({data.timezone || '—'}) · DST:{' '}
          {DST_LABELS[data.dst_resolution] || data.dst_resolution || '—'}
        </span>
        <span className="v4-row__meta">
          {data.approval && data.approval.approval_id
            ? `Одобрено: ${data.approval.approval_id} · актор ${data.approval.actor || '—'} · ${data.approval.occurred_at || '—'}`
            : 'Одобрения нет'}
        </span>
        {confirmed ? (
          <span className="v4-row__meta" data-publication-confirmed="true">
            Опубликовано: post ID <code>{data.publication.platform_post_id}</code>
            {data.publication.published_at ? ` (${data.publication.published_at})` : ''}
          </span>
        ) : null}
        {showsIntegrityAnomaly ? (
          <span className="v4-row__meta" role="alert" data-integrity="unconfirmed-published">
            Сервер отметил запись как «опубликовано», но не подтвердил ID поста — статус не считается достоверным.
          </span>
        ) : null}
        {data.error_code ? (
          <span className="v4-row__meta" role="alert" data-error-code={data.error_code}>
            Ошибка: <code>{data.error_code}</code>
          </span>
        ) : null}
        <CalendarRowActions item={item} onTransition={onTransition} transitionOutcome={transitionOutcome} />
      </div>
    </li>
  )
}

// EMPTY counts as known, not just READY/PARTIAL/STALE: a genuinely empty
// read has already told us there are zero masters, which is exactly as
// actionable as a non-empty list -- only LOADING/UNAVAILABLE/ERROR mean this
// form does not yet know what exists.
function mastersFromCalendar(calendar) {
  const resolved =
    calendar &&
    (calendar.state === DataState.READY ||
      calendar.state === DataState.PARTIAL ||
      calendar.state === DataState.STALE ||
      calendar.state === DataState.EMPTY)
  if (!resolved) return { masters: [], known: false }
  const items = (calendar.data && calendar.data.items) || []
  const masters = items
    .filter(item => item.entry_kind === 'master')
    .map(item => ({
      entry_id: item.entry_id,
      content_lineage_ref: (item.data && item.data.content_lineage && item.data.content_lineage.ref) || '',
      state: item.data && item.data.state,
    }))
  return { masters, known: true }
}

export default function ContentCalendar({
  calendar = null,
  onCreateMaster = null,
  createMasterOutcome = null,
  onCreateOverride = null,
  createOverrideOutcome = null,
  onTransition = null,
  transitionOutcome = null,
}) {
  const masterBusy = Boolean(createMasterOutcome) && createMasterOutcome.state === 'sending'
  const overrideBusy = Boolean(createOverrideOutcome) && createOverrideOutcome.state === 'sending'
  const { masters, known: mastersKnown } = mastersFromCalendar(calendar)

  return (
    <div className="v4-grid">
      <Card title="Новая мастер-запись" hint="Ссылается на существующий content lineage; провайдер не вызывается">
        <MasterCreateForm onCreate={onCreateMaster} busy={masterBusy} outcome={createMasterOutcome} />
      </Card>

      <Card title="Новый Account Edition override" hint="Копия расписания под конкретный аккаунт с собственным временем">
        <OverrideCreateForm
          onCreate={onCreateOverride}
          busy={overrideBusy}
          outcome={createOverrideOutcome}
          masters={masters}
          mastersKnown={mastersKnown}
        />
      </Card>

      <Card title="Записи расписания" wide hint="Мастер-записи и Account Edition — из Publication Calendar Core (PR #155)">
        <Envelope value={calendar}>
          {data => {
            const items = (data && data.items) || []
            if (!items.length) return <Empty>Расписание пусто.</Empty>
            const masterItems = items.filter(item => item.entry_kind === 'master')
            const editionItems = items.filter(item => item.entry_kind === 'edition')
            return (
              <>
                <h3 className="v4-row__meta">Мастер-расписание</h3>
                {masterItems.length ? (
                  <ul className="v4-list">
                    {masterItems.map(item => (
                      <CalendarRow key={item.entry_id} item={item} onTransition={onTransition} transitionOutcome={transitionOutcome} />
                    ))}
                  </ul>
                ) : (
                  <p className="v4-row__meta">Мастер-записей нет.</p>
                )}
                <h3 className="v4-row__meta">Account Edition — копии и overrides</h3>
                {editionItems.length ? (
                  <ul className="v4-list">
                    {editionItems.map(item => (
                      <CalendarRow key={item.entry_id} item={item} onTransition={onTransition} transitionOutcome={transitionOutcome} />
                    ))}
                  </ul>
                ) : (
                  <p className="v4-row__meta">Overrides нет.</p>
                )}
                {data.freshness && data.freshness.complete === false ? (
                  <p className="v4-row__meta">Список неполный. Показаны не все записи проекта.</p>
                ) : null}
              </>
            )
          }}
        </Envelope>
      </Card>
    </div>
  )
}
