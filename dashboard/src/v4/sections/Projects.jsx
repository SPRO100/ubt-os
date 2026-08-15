/**
 * Projects -- current project at a glance, plus creating a new one.
 *
 * Previously this was a small popover next to the project switcher in the
 * context strip; moved into its own left-nav section because that popover
 * both hid the create form (an operator could miss it entirely) and hid its
 * own validation message when a required field was left blank -- which read
 * as "the button doesn't work" rather than "fill in the name."
 */
import { useState } from 'react'
import { Card, Field } from '../ui'
import { Envelope } from '../states'

function CurrentProjectCard({ context }) {
  return (
    <Card title="Текущий проект">
      <Envelope value={context}>
        {data =>
          // `Envelope` evaluates its render-prop child unconditionally to
          // build the tree it hands to `StateBlock` -- `StateBlock` only
          // ever *displays* it for ready/partial/stale, but the callback
          // itself still runs with `data: null` for every other state
          // (unavailable/error/empty/loading), so this must not dereference
          // `data` before checking it exists.
          !data ? null : (
          <dl className="v4-row" style={{ display: 'grid', gap: '0.4rem' }}>
            <div>
              <dt className="v4-row__meta">ID проекта</dt>
              <dd>{data.project_id || '—'}</dd>
            </div>
            <div>
              <dt className="v4-row__meta">Цель</dt>
              <dd>{data.goal || '—'}</dd>
            </div>
            <div>
              <dt className="v4-row__meta">Период</dt>
              <dd>{data.period || '—'}</dd>
            </div>
            <div>
              <dt className="v4-row__meta">Статус</dt>
              <dd>
                {data.paused === true ? 'Работа остановлена' : data.paused === false ? 'Активен' : 'Статус неизвестен'}
              </dd>
            </div>
          </dl>
          )
        }
      </Envelope>
    </Card>
  )
}

function CreateProjectCard({ onCreate, outcome }) {
  const [name, setName] = useState('')
  const [goal, setGoal] = useState('')
  const [primaryKpi, setPrimaryKpi] = useState('')
  const [conversionEvents, setConversionEvents] = useState('')
  const [description, setDescription] = useState('')
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [attemptedSubmit, setAttemptedSubmit] = useState(false)
  const busy = Boolean(outcome) && outcome.state === 'sending'
  const nameMissing = !name.trim()

  return (
    <Card title="Создать проект">
      <form
        aria-busy={busy ? 'true' : 'false'}
        onSubmit={event => {
          event.preventDefault()
          setAttemptedSubmit(true)
          if (busy || !onCreate || nameMissing) return
          onCreate({ name, goal, primaryKpi, conversionEvents, description })
          setName('')
          setGoal('')
          setPrimaryKpi('')
          setConversionEvents('')
          setDescription('')
        }}
      >
        <div className="v4-thread__composer">
          <Field label="Название проекта">
            <input
              className="v4-thread__input"
              type="text"
              value={name}
              onChange={event => setName(event.target.value)}
              placeholder="Напр. Запуск в РФ"
              disabled={busy}
            />
          </Field>
        </div>

        <button
          type="button"
          className="v4-settings-button"
          onClick={() => setShowAdvanced(value => !value)}
          aria-expanded={showAdvanced ? 'true' : 'false'}
        >
          {showAdvanced ? 'Скрыть дополнительные поля' : 'Дополнительные поля (необязательно)'}
        </button>

        {showAdvanced ? (
          <>
            <div className="v4-thread__composer">
              <Field label="Цель проекта (по умолчанию — название)">
                <input
                  className="v4-thread__input"
                  type="text"
                  value={goal}
                  onChange={event => setGoal(event.target.value)}
                  placeholder="Что этот проект должен сделать"
                  disabled={busy}
                />
              </Field>
              <Field label="Главная метрика успеха (по умолчанию — revenue)">
                <input
                  className="v4-thread__input"
                  type="text"
                  value={primaryKpi}
                  onChange={event => setPrimaryKpi(event.target.value)}
                  placeholder="Напр. выручка"
                  disabled={busy}
                />
              </Field>
            </div>
            <div className="v4-thread__composer">
              <Field label="События конверсии, через запятую (по умолчанию — LEAD)">
                <input
                  className="v4-thread__input"
                  type="text"
                  value={conversionEvents}
                  onChange={event => setConversionEvents(event.target.value)}
                  placeholder="Напр. лид, покупка"
                  disabled={busy}
                />
              </Field>
              <Field label="Описание (необязательно)">
                <input
                  className="v4-thread__input"
                  type="text"
                  value={description}
                  onChange={event => setDescription(event.target.value)}
                  placeholder="Короткое описание"
                  disabled={busy}
                />
              </Field>
            </div>
          </>
        ) : null}

        <div className="v4-thread__composer">
          <button type="submit" className="v4-thread__send" disabled={busy || !onCreate} aria-busy={busy ? 'true' : 'false'}>
            Создать проект
          </button>
        </div>

        {attemptedSubmit && nameMissing ? (
          <p className="v4-row__meta" role="alert">
            Заполните название проекта.
          </p>
        ) : null}
        {busy ? (
          <p className="v4-row__meta" role="status" aria-live="polite">
            Создание…
          </p>
        ) : null}
        {outcome && outcome.state === 'succeeded' ? (
          <p className="v4-row__meta" role="status" aria-live="polite" data-outcome="succeeded">
            Проект создан. После обновления страницы он станет доступен для выбора.
          </p>
        ) : null}
        {outcome && outcome.state === 'duplicate' ? (
          <p className="v4-row__meta" role="status" aria-live="polite" data-outcome="duplicate">
            Такой проект уже создавался — новый не добавлен.
          </p>
        ) : null}
        {outcome && outcome.state === 'failed' ? (
          <p className="v4-row__meta" role="alert" data-outcome="failed">
            Не удалось создать проект: <code>{outcome.reason}</code>
          </p>
        ) : null}
      </form>
    </Card>
  )
}

export default function Projects({ context = null, onCreateProject = null, createProjectOutcome = null }) {
  return (
    <div className="v4-grid">
      <CurrentProjectCard context={context} />
      <CreateProjectCard onCreate={onCreateProject} outcome={createProjectOutcome} />
    </div>
  )
}
