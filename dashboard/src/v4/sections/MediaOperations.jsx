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
import { useState } from 'react'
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

function StatusPill({ status }) {
  const tone = STATUS_TONE[status]
  return <span className={`v4-pill${tone ? ` v4-pill--${tone}` : ''}`}>{STATUS_LABELS[status] || status}</span>
}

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

  if (!onCreate) return null

  function buildPayload() {
    const subproject = subprojectId.trim()
    if (!subproject) return null
    if (type === 'caption' || type === 'tts') {
      return text.trim() ? { subprojectId: subproject, text: text.trim() } : null
    }
    if (type === 'video_stock') {
      return blueprintId.trim() && prompt.trim()
        ? { subprojectId: subproject, blueprintId: blueprintId.trim(), prompt: prompt.trim() }
        : null
    }
    if (type === 'video_uniqualize') {
      const ids = accountIds.split(',').map(value => value.trim()).filter(Boolean)
      if (!artifactId.trim() || !contentHash.trim() || !payload.trim() || !ids.length) return null
      return {
        subprojectId: subproject,
        source: { artifactId: artifactId.trim(), stage, contentHash: contentHash.trim(), payload: payload.trim(), provenance: [] },
        accountIds: ids,
      }
    }
    if (type === 'video_delete') {
      return storageRef.trim() ? { subprojectId: subproject, storageRef: storageRef.trim() } : null
    }
    if (type === 'video_cleanup_expired') {
      const refs = storageRefs.split(',').map(value => value.trim()).filter(Boolean)
      return refs.length ? { subprojectId: subproject, storageRefs: refs } : null
    }
    return null
  }

  const payloadReady = buildPayload()

  return (
    <form
      onSubmit={event => {
        event.preventDefault()
        if (payloadReady) onCreate(type, payloadReady)
      }}
    >
      <div className="v4-thread__composer">
        <select
          className="v4-switcher"
          aria-label="Тип операции"
          value={type}
          onChange={event => setType(event.target.value)}
          disabled={busy}
        >
          {OPERATION_TYPES.map(item => (
            <option key={item.value} value={item.value}>
              {item.label}
            </option>
          ))}
        </select>
        <input
          className="v4-thread__input"
          type="text"
          value={subprojectId}
          onChange={event => setSubprojectId(event.target.value)}
          placeholder="ID подпроекта"
          aria-label="ID подпроекта"
          disabled={busy}
        />
      </div>

      {type === 'caption' || type === 'tts' ? (
        <div className="v4-thread__composer">
          <input
            className="v4-thread__input"
            type="text"
            value={text}
            onChange={event => setText(event.target.value)}
            placeholder="Текст"
            aria-label="Текст"
            disabled={busy}
          />
        </div>
      ) : null}

      {type === 'video_stock' ? (
        <>
          <div className="v4-thread__composer">
            <input
              className="v4-thread__input"
              type="text"
              value={blueprintId}
              onChange={event => setBlueprintId(event.target.value)}
              placeholder="ID блюпринта"
              aria-label="ID блюпринта"
              disabled={busy}
            />
          </div>
          <div className="v4-thread__composer">
            <input
              className="v4-thread__input"
              type="text"
              value={prompt}
              onChange={event => setPrompt(event.target.value)}
              placeholder="Промпт"
              aria-label="Промпт"
              disabled={busy}
            />
          </div>
        </>
      ) : null}

      {type === 'video_uniqualize' ? (
        <>
          <div className="v4-thread__composer">
            <input
              className="v4-thread__input"
              type="text"
              value={artifactId}
              onChange={event => setArtifactId(event.target.value)}
              placeholder="ID исходного артефакта"
              aria-label="ID исходного артефакта"
              disabled={busy}
            />
            <select
              className="v4-switcher"
              aria-label="Стадия артефакта"
              value={stage}
              onChange={event => setStage(event.target.value)}
              disabled={busy}
            >
              <option value="master">master</option>
              <option value="revision">revision</option>
              <option value="platform_variant">platform_variant</option>
            </select>
          </div>
          <div className="v4-thread__composer">
            <input
              className="v4-thread__input"
              type="text"
              value={contentHash}
              onChange={event => setContentHash(event.target.value)}
              placeholder="sha256 содержимого (64 hex-символа)"
              aria-label="sha256 содержимого артефакта"
              disabled={busy}
            />
          </div>
          <div className="v4-thread__composer">
            <input
              className="v4-thread__input"
              type="text"
              value={payload}
              onChange={event => setPayload(event.target.value)}
              placeholder="Содержимое артефакта"
              aria-label="Содержимое артефакта"
              disabled={busy}
            />
          </div>
          <div className="v4-thread__composer">
            <input
              className="v4-thread__input"
              type="text"
              value={accountIds}
              onChange={event => setAccountIds(event.target.value)}
              placeholder="ID целевых аккаунтов через запятую"
              aria-label="ID целевых аккаунтов через запятую"
              disabled={busy}
            />
          </div>
        </>
      ) : null}

      {type === 'video_delete' ? (
        <div className="v4-thread__composer">
          <input
            className="v4-thread__input"
            type="text"
            value={storageRef}
            onChange={event => setStorageRef(event.target.value)}
            placeholder="Ссылка на файл в хранилище"
            aria-label="Ссылка на файл в хранилище"
            disabled={busy}
          />
        </div>
      ) : null}

      {type === 'video_cleanup_expired' ? (
        <div className="v4-thread__composer">
          <input
            className="v4-thread__input"
            type="text"
            value={storageRefs}
            onChange={event => setStorageRefs(event.target.value)}
            placeholder="Ссылки на файлы через запятую"
            aria-label="Ссылки на файлы через запятую"
            disabled={busy}
          />
        </div>
      ) : null}

      <div className="v4-thread__composer">
        <button type="submit" className="v4-thread__send" disabled={busy || !payloadReady} aria-busy={busy ? 'true' : 'false'}>
          Создать операцию
        </button>
      </div>

      {/* Honest, non-overlapping outcomes -- never a success shown ahead of
          the server's own confirmed response. `duplicate` (409) is real work
          already recorded, not a failure and not fabricated fresh work. */}
      {outcome && outcome.state === 'succeeded' ? (
        <p className="v4-row__meta" role="status" aria-live="polite" data-outcome="succeeded">
          Операция создана: {outcome.operationId || '—'}. Статус появится в списке ниже.
        </p>
      ) : null}
      {outcome && outcome.state === 'duplicate' ? (
        <p className="v4-row__meta" role="status" aria-live="polite" data-outcome="duplicate">
          Такая операция уже зарегистрирована — новая не создана. <code>{outcome.reason}</code>
        </p>
      ) : null}
      {outcome && outcome.state === 'failed' ? (
        <p className="v4-row__meta" role="alert" data-outcome="failed">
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
