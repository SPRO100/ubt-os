/**
 * Media Operations — the durable registry for the six canonical,
 * provider-neutral media dispatch routes (caption, TTS, stock video,
 * uniqualize, delete, cleanup-expired; `media_contracts.py`/`routers/media.py`,
 * PR #147) and their append-only history (`MediaOperationStore`,
 * `media-operations` list/detail, PR #151).
 *
 * This screen creates operations and reads them back from the registry --
 * nothing here renders a video, an audio player, an image preview, or a
 * publication calendar. There is no canonical read model for a media
 * preview or a publication schedule yet, so none is invented: a created
 * operation shows its own real id, type and status, never a fabricated
 * asset. `provider_unavailable`, an empty registry, a capped (partial) list
 * and a genuine failure all render through the same honest `Envelope`/
 * `StateBlock` machinery every other section already uses -- none of them
 * is dressed up as a quiet success.
 */
import { useEffect, useRef, useState } from 'react'
import { Envelope } from '../states'
import { Card, Empty } from '../ui'

const OPERATION_TYPES = Object.freeze([
  { value: 'caption', label: 'Субтитры' },
  { value: 'tts', label: 'Озвучка' },
  { value: 'video_stock', label: 'Стоковое видео' },
  { value: 'video_uniqualize', label: 'Уникализация видео' },
  { value: 'video_delete', label: 'Удаление файла' },
  { value: 'video_cleanup_expired', label: 'Очистка истёкших файлов' },
])

const OPERATION_TYPE_LABELS = Object.freeze(
  Object.fromEntries(OPERATION_TYPES.map(item => [item.value, item.label])),
)

/** `MediaOperationItem.status` / `MediaOperationAttempt.status` (media_contracts.py) -- one shared vocabulary. */
const STATUS_LABELS = Object.freeze({
  queued: 'В очереди',
  running: 'Выполняется',
  retry_wait: 'Ожидает повтора',
  succeeded: 'Успешно',
  failed: 'Ошибка',
  cancelled: 'Отменено',
  unavailable: 'Недоступно',
})

const STATUS_TONE = Object.freeze({
  succeeded: 'ok',
  failed: 'danger',
  unavailable: 'danger',
  queued: 'warn',
  running: 'warn',
  retry_wait: 'warn',
})

/**
 * Status is never color-only: the pill's tone is decorative, but the text
 * (`STATUS_LABELS`) is what actually says what the status is, both here and
 * on each attempt row below (WCAG 1.4.1).
 */
function StatusPill({ status }) {
  const tone = STATUS_TONE[status]
  return <span className={`v4-pill${tone ? ` v4-pill--${tone}` : ''}`}>{STATUS_LABELS[status] || status}</span>
}

/**
 * A native `<label>` wrapping its own caption and control -- the accessible
 * name and the visible text are the same element, so they can never drift
 * apart (WCAG 2.5.3 by construction, not by duplicating `aria-label`
 * alongside a `<label>` and hoping the two stay in sync). The caption reuses
 * `.v4-row__meta`'s existing small/muted text style; the grid layout is an
 * inline style, the same one-off-structure convention already used
 * throughout Today.jsx/Approvals.jsx/ProjectBrain.jsx -- no new CSS class.
 */
function Field({ label, children }) {
  return (
    <label style={{ display: 'grid', gap: '0.2rem', flex: 1, minWidth: '10rem' }}>
      <span className="v4-row__meta">{label}</span>
      {children}
    </label>
  )
}

const CONTENT_HASH_PATTERN = /^[0-9a-f]{64}$/

/** Visible names for every field any of the six typed forms can show, used to name exactly what is missing. */
const FIELD_LABELS = Object.freeze({
  subprojectId: 'ID подпроекта',
  text: 'Текст',
  blueprintId: 'ID блюпринта',
  prompt: 'Промпт',
  artifactId: 'ID исходного артефакта',
  contentHash: 'sha256 содержимого артефакта',
  payload: 'Содержимое артефакта',
  accountIds: 'ID целевых аккаунтов через запятую',
  storageRef: 'Ссылка на файл в хранилище',
  storageRefs: 'Ссылки на файлы через запятую',
})

/** Exactly the required fields `media_contracts.py` declares for each route -- optional fields are not listed. */
const REQUIRED_FIELDS_BY_TYPE = Object.freeze({
  caption: ['subprojectId', 'text'],
  tts: ['subprojectId', 'text'],
  video_stock: ['subprojectId', 'blueprintId', 'prompt'],
  video_uniqualize: ['subprojectId', 'artifactId', 'contentHash', 'payload', 'accountIds'],
  video_delete: ['subprojectId', 'storageRef'],
  video_cleanup_expired: ['subprojectId', 'storageRefs'],
})

/**
 * One field group per operation type, built from the exact typed request
 * each canonical media route requires (`MediaTextRequest`,
 * `VideoStockRequest`, `UniqualizeRequest`, `StorageRefRequest`,
 * `CleanupRequest` in `media_contracts.py`) -- only the fields with no
 * server-side default are collected here; every optional field the BFF
 * client itself already defaults (width, height, format, ...) is left to it.
 */
function CreateOperationForm({ onCreate, busy, outcome }) {
  const [type, setType] = useState('caption')
  const [subprojectId, setSubprojectId] = useState('')
  const [text, setText] = useState('')
  const [blueprintId, setBlueprintId] = useState('')
  const [prompt, setPrompt] = useState('')
  const [artifactId, setArtifactId] = useState('')
  const [stage, setStage] = useState('master')
  const [contentHash, setContentHash] = useState('')
  const [payload, setPayload] = useState('')
  const [accountIds, setAccountIds] = useState('')
  const [storageRef, setStorageRef] = useState('')
  const [storageRefs, setStorageRefs] = useState('')
  // Only start naming missing fields once the operator has actually tried to
  // submit -- nagging about a field nobody has touched yet is not a
  // validation error, it is noise. A counter, not a boolean: it also drives
  // the focus effect below, so submitting invalid a second time re-announces
  // the message even though it never disappeared in between.
  const [attemptedSubmit, setAttemptedSubmit] = useState(false)
  const [invalidSubmitCount, setInvalidSubmitCount] = useState(0)
  const outcomeRef = useRef(null)
  const validationRef = useRef(null)

  const values = { subprojectId, text, blueprintId, prompt, artifactId, contentHash, payload, accountIds, storageRef, storageRefs }

  // Every outcome the server actually confirmed (succeeded/duplicate/failed)
  // moves focus to its own announcement -- a keyboard/screen-reader user
  // gets told what happened without hunting for it. `sending` never moves
  // focus: it is not a resolved outcome yet.
  useEffect(() => {
    if (outcome && outcome.state !== 'sending') {
      outcomeRef.current?.focus()
    }
  }, [outcome])

  // A ref set inside the submit handler itself would still point at last
  // render's (absent) validation paragraph -- `attemptedSubmit` flips true
  // in the same batch, so the DOM node this ref attaches to only exists
  // after that render commits. Focus has to wait for the effect that runs
  // after commit, same as the outcome effect above.
  useEffect(() => {
    if (invalidSubmitCount > 0) {
      validationRef.current?.focus()
    }
  }, [invalidSubmitCount])

  if (!onCreate) return null

  function missingOrInvalidFields() {
    const required = REQUIRED_FIELDS_BY_TYPE[type] || []
    const problems = []
    for (const field of required) {
      if (!values[field] || !values[field].trim()) {
        problems.push(FIELD_LABELS[field])
      }
    }
    if (type === 'video_uniqualize' && contentHash.trim() && !CONTENT_HASH_PATTERN.test(contentHash.trim())) {
      problems.push(`${FIELD_LABELS.contentHash} (нужны 64 hex-символа)`)
    }
    return problems
  }

  function buildPayload() {
    if (missingOrInvalidFields().length) return null
    const subproject = subprojectId.trim()
    if (type === 'caption' || type === 'tts') {
      return { subprojectId: subproject, text: text.trim() }
    }
    if (type === 'video_stock') {
      return { subprojectId: subproject, blueprintId: blueprintId.trim(), prompt: prompt.trim() }
    }
    if (type === 'video_uniqualize') {
      const ids = accountIds.split(',').map(value => value.trim()).filter(Boolean)
      if (!ids.length) return null
      return {
        subprojectId: subproject,
        source: { artifactId: artifactId.trim(), stage, contentHash: contentHash.trim(), payload: payload.trim(), provenance: [] },
        accountIds: ids,
      }
    }
    if (type === 'video_delete') {
      return { subprojectId: subproject, storageRef: storageRef.trim() }
    }
    if (type === 'video_cleanup_expired') {
      const refs = storageRefs.split(',').map(value => value.trim()).filter(Boolean)
      return refs.length ? { subprojectId: subproject, storageRefs: refs } : null
    }
    return null
  }

  const problems = missingOrInvalidFields()
  const payloadReady = problems.length === 0 ? buildPayload() : null

  return (
    <form
      aria-busy={busy ? 'true' : 'false'}
      onSubmit={event => {
        event.preventDefault()
        setAttemptedSubmit(true)
        // Defensive even though the button is already disabled for both
        // cases: Enter-to-submit inside a text field must not bypass either
        // guard, and no scope/handler must never reach the network.
        if (busy || !onCreate) return
        if (!payloadReady) {
          setInvalidSubmitCount(count => count + 1)
          return
        }
        onCreate(type, payloadReady)
      }}
    >
      <div className="v4-thread__composer">
        <Field label="Тип операции">
          <select
            className="v4-switcher"
            value={type}
            onChange={event => {
              setType(event.target.value)
              setAttemptedSubmit(false)
            }}
            disabled={busy}
          >
            {OPERATION_TYPES.map(item => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="ID подпроекта">
          <input
            className="v4-thread__input"
            type="text"
            value={subprojectId}
            onChange={event => setSubprojectId(event.target.value)}
            placeholder="ID подпроекта"
            disabled={busy}
          />
        </Field>
      </div>

      {type === 'caption' || type === 'tts' ? (
        <div className="v4-thread__composer">
          <Field label="Текст">
            <input
              className="v4-thread__input"
              type="text"
              value={text}
              onChange={event => setText(event.target.value)}
              placeholder="Текст"
              disabled={busy}
            />
          </Field>
        </div>
      ) : null}

      {type === 'video_stock' ? (
        <>
          <div className="v4-thread__composer">
            <Field label="ID блюпринта">
              <input
                className="v4-thread__input"
                type="text"
                value={blueprintId}
                onChange={event => setBlueprintId(event.target.value)}
                placeholder="ID блюпринта"
                disabled={busy}
              />
            </Field>
          </div>
          <div className="v4-thread__composer">
            <Field label="Промпт">
              <input
                className="v4-thread__input"
                type="text"
                value={prompt}
                onChange={event => setPrompt(event.target.value)}
                placeholder="Промпт"
                disabled={busy}
              />
            </Field>
          </div>
        </>
      ) : null}

      {type === 'video_uniqualize' ? (
        <>
          <div className="v4-thread__composer">
            <Field label="ID исходного артефакта">
              <input
                className="v4-thread__input"
                type="text"
                value={artifactId}
                onChange={event => setArtifactId(event.target.value)}
                placeholder="ID исходного артефакта"
                disabled={busy}
              />
            </Field>
            <Field label="Стадия артефакта">
              <select className="v4-switcher" value={stage} onChange={event => setStage(event.target.value)} disabled={busy}>
                <option value="master">master</option>
                <option value="revision">revision</option>
                <option value="platform_variant">platform_variant</option>
              </select>
            </Field>
          </div>
          <div className="v4-thread__composer">
            <Field label="sha256 содержимого артефакта">
              <input
                className="v4-thread__input"
                type="text"
                value={contentHash}
                onChange={event => setContentHash(event.target.value)}
                placeholder="64 hex-символа"
                disabled={busy}
              />
            </Field>
          </div>
          <div className="v4-thread__composer">
            <Field label="Содержимое артефакта">
              <input
                className="v4-thread__input"
                type="text"
                value={payload}
                onChange={event => setPayload(event.target.value)}
                placeholder="Содержимое артефакта"
                disabled={busy}
              />
            </Field>
          </div>
          <div className="v4-thread__composer">
            <Field label="ID целевых аккаунтов через запятую">
              <input
                className="v4-thread__input"
                type="text"
                value={accountIds}
                onChange={event => setAccountIds(event.target.value)}
                placeholder="acc-1, acc-2"
                disabled={busy}
              />
            </Field>
          </div>
        </>
      ) : null}

      {type === 'video_delete' ? (
        <div className="v4-thread__composer">
          <Field label="Ссылка на файл в хранилище">
            <input
              className="v4-thread__input"
              type="text"
              value={storageRef}
              onChange={event => setStorageRef(event.target.value)}
              placeholder="Ссылка на файл в хранилище"
              disabled={busy}
            />
          </Field>
        </div>
      ) : null}

      {type === 'video_cleanup_expired' ? (
        <div className="v4-thread__composer">
          <Field label="Ссылки на файлы через запятую">
            <input
              className="v4-thread__input"
              type="text"
              value={storageRefs}
              onChange={event => setStorageRefs(event.target.value)}
              placeholder="storage://a, storage://b"
              disabled={busy}
            />
          </Field>
        </div>
      ) : null}

      <div className="v4-thread__composer">
        <button type="submit" className="v4-thread__send" disabled={busy || problems.length > 0} aria-busy={busy ? 'true' : 'false'}>
          Создать операцию
        </button>
      </div>

      {/* Named per-field validation, not just a disabled button with no
          explanation -- only shown once the operator has tried to submit,
          and cleared the moment every problem is fixed. */}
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

      {/* Honest, non-overlapping outcomes -- never a success shown ahead of
          the server's own confirmed response. `duplicate` (409) is real work
          already recorded, not a failure and not fabricated fresh work. Each
          is focusable (tabIndex=-1, programmatic only) so the effect above
          can hand focus to whichever one just appeared. */}
      {outcome && outcome.state === 'succeeded' ? (
        <p className="v4-row__meta" role="status" aria-live="polite" tabIndex={-1} ref={outcomeRef} data-outcome="succeeded">
          Операция создана: {outcome.operationId || '—'}. Статус появится в списке ниже.
        </p>
      ) : null}
      {outcome && outcome.state === 'duplicate' ? (
        <p className="v4-row__meta" role="status" aria-live="polite" tabIndex={-1} ref={outcomeRef} data-outcome="duplicate">
          Такая операция уже зарегистрирована — новая не создана. <code>{outcome.reason}</code>
        </p>
      ) : null}
      {outcome && outcome.state === 'failed' ? (
        <p className="v4-row__meta" role="alert" tabIndex={-1} ref={outcomeRef} data-outcome="failed">
          Операция не выполнена: <code>{outcome.reason}</code>
        </p>
      ) : null}
    </form>
  )
}

export default function MediaOperations({ operations = null, onCreate = null, createOutcome = null }) {
  const busy = Boolean(createOutcome) && createOutcome.state === 'sending'
  return (
    <div className="v4-grid">
      <Card title="Новая операция" hint="Только допустимые поля контракта; провайдер не подделывается">
        <CreateOperationForm onCreate={onCreate} busy={busy} outcome={createOutcome} />
      </Card>

      <Card title="Операции" wide hint="Из реестра медиа-операций; неполный список отмечен честно">
        <Envelope value={operations}>
          {data => {
            const items = (data && data.items) || []
            const freshness = data && data.freshness
            if (!items.length) return <Empty>Операций нет.</Empty>
            return (
              <>
                <ul className="v4-list">
                  {items.map(item => (
                    <li key={item.operation_id} className="v4-row" data-status={item.status}>
                      <div style={{ display: 'grid', gap: '0.2rem', width: '100%' }}>
                        <span className="v4-row__title">
                          {OPERATION_TYPE_LABELS[item.operation_type] || item.operation_type} <StatusPill status={item.status} />
                        </span>
                        <span className="v4-row__meta">
                          Подпроект: {item.subproject_id} · попыток: {item.attempts_count}
                          {item.updated_at ? ` · обновлено ${item.updated_at}` : ''}
                        </span>
                        {item.error ? (
                          <span className="v4-row__meta" role="alert" data-error-code={item.error.code}>
                            Ошибка: <code>{item.error.code}</code>
                            {item.error.summary ? ` — ${item.error.summary}` : ''}
                            {item.error.retryable ? ' (можно повторить)' : ''}
                          </span>
                        ) : null}
                        {item.attempts && item.attempts.length ? (
                          <ul style={{ display: 'grid', gap: '0.15rem', margin: 0, padding: 0, listStyle: 'none' }}>
                            {item.attempts.map(attempt => (
                              <li key={attempt.attempt_id} className="v4-row__meta">
                                Попытка {attempt.attempt_no}: {STATUS_LABELS[attempt.status] || attempt.status}
                                {attempt.error_summary ? ` — ${attempt.error_summary}` : ''}
                              </li>
                            ))}
                          </ul>
                        ) : null}
                      </div>
                    </li>
                  ))}
                </ul>
                {freshness && freshness.complete === false ? (
                  <p className="v4-row__meta">
                    Список неполный (лимит: {freshness.limit ?? '—'}). Показаны не все операции проекта.
                  </p>
                ) : null}
              </>
            )
          }}
        </Envelope>
      </Card>
    </div>
  )
}
