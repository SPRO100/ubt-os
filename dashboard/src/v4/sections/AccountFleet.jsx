/**
 * Account fleet and health.
 *
 * The core's verdict carries its reasons, and this screen shows them. An
 * operator looking at a blocked account needs to know which signal blocked
 * it, not merely that something did.
 *
 * Two distinctions from the core are kept visible because they change what
 * you should do: a degraded account may still publish, and a deliberate stop
 * is marked as deliberate so nobody tries to "fix" it by re-running a sweep.
 *
 * `fleet`/`summary` below read the legacy `control-surfaces/fleet` route,
 * which depends on `app.state.control_surface_resolver` -- wired only in
 * test fixtures, never in production (`docs/design/account-fleet-v4-
 * binding-plan.md`). That binding is not touched by anything in this file:
 * it stays exactly as structurally-unreachable-in-production as before.
 *
 * `accounts`/`accountsSummary`/`accountDetail` below are the real,
 * separate Account Fleet canonical read model (`list_accounts`/
 * `get_account`, PR #166, `/workspaces/{id}/projects/{id}/accounts[...]`)
 * -- a project/workspace-scoped, normally-authenticated FastAPI route with
 * no resolver dependency at all. Read-only: PR #166 adds no mutation
 * contract for account status, so nothing here writes anything.
 *
 * The `edition_binding` summary shown in the list/detail rows below is now
 * backed by the real canonical `account_edition_bindings` table (migration
 * 36, PR #172) -- `unavailable` still means exactly what it says
 * (`account_edition_identifier_not_persisted`, i.e. no active row for that
 * account), never a placeholder for "not implemented".
 *
 * `editionBinding`/`editionRole`/`onBindEdition`/`onUnbindEdition` below are
 * a *separate*, dedicated identity boundary on top of the same table: the
 * GET/POST/DELETE `.../accounts/{account_id}/account-edition-binding` route
 * (PR #172) exposes the full binding row (binding_id/state/version/
 * timestamps, not just the summary) and lets the workspace owner bind/unbind
 * it. `account_edition_id` is always labelled as exactly that -- an edition
 * identifier -- and is never substituted for or displayed as an
 * `account_reference`, which this boundary does not use or expose.
 */
import { useState } from 'react'
import { Envelope } from '../states'
import { Card, Empty, Field } from '../ui'
import { DataState } from '../contracts'

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

/** `fleet_accounts.risk_class` (`deploy/21_publication_fleet.sql`) -- a distinct, real field from the core's health/safety verdict above, not a derived risk level. */
const RISK_CLASS_LABELS = Object.freeze({
  white: 'White',
  general: 'General',
  experimental: 'Экспериментальный',
  high_risk: 'Высокий риск',
  unknown: 'Неизвестно',
})

/** `fleet_accounts.status` (or the latest `account_health_events.current_status`, whichever the read model picked) -- shown with its real label when known, the raw value otherwise, never guessed. */
const ACCOUNT_STATUS_LABELS = Object.freeze({
  active: 'Активен',
  warming: 'Прогрев',
  limited: 'Лимитирован',
  degraded: 'Деградировал',
  token_expiring: 'Токен истекает', // secret-scan: allow — canonical account status label, not a credential
  auth_failed: 'Ошибка авторизации',
  restricted: 'Ограничен',
  paused: 'На паузе',
  quarantined: 'В карантине',
  archived: 'В архиве',
  unknown: 'Неизвестно',
})

const FRESHNESS_LABELS = Object.freeze({
  fresh: 'Свежее',
  stale: 'Устарело',
  unknown: 'Неизвестно',
})

const PROVENANCE_LABELS = Object.freeze({
  fleet_accounts: 'fleet_accounts',
  account_health_events: 'account_health_events',
  mixed: 'fleet_accounts + account_health_events',
})

/** Per-item `availability` -- the row's own data completeness, distinct from the envelope-level loading/empty/partial/unavailable state of the whole read. */
const AVAILABILITY_LABELS = Object.freeze({
  ready: 'Полные данные',
  partial: 'Частичные данные',
  unavailable: 'Недоступно',
})

const EDITION_BINDING_LABELS = Object.freeze({
  available: 'Привязано',
  unavailable: 'Недоступно',
})

/** `AccountEditionBindingItem.state` (`account_edition_bindings`, migration 36) -- distinct from the summary labels above, this is the canonical binding row's own lifecycle. */
const BINDING_STATE_LABELS = Object.freeze({
  active: 'Активна',
  unbound: 'Отвязана',
})

/**
 * `AccountFleetItem.health`/`.safety` (PR #166) use the identical
 * `account_health.py` vocabulary the legacy table above already renders --
 * these two label maps are shared by both tables rather than duplicated.
 */
const HEALTH_LABELS = Object.freeze({
  healthy: 'Здоров',
  degraded: 'Деградировал',
  paused: 'На паузе',
  blocked: 'Заблокирован',
})

const SAFETY_LABELS = Object.freeze({
  normal: 'Обычный режим',
  warmup: 'Прогрев',
  rate_limited: 'Лимит платформы',
  manual_review: 'Нужен человек',
  paused: 'Остановлен',
})

const REASON_LABELS = Object.freeze({
  all_signals_ok: 'Все сигналы в норме',
  deliberate_state_preserved: 'Состояние выставлено вручную и сохранено',
  explicitly_blocked: 'Платформа отказала явно',
  authentication_failing: 'Аутентификация не проходит',
  authentication_expiring: 'Токен скоро истечёт',
  platform_standing_failing: 'Проблема со статусом на платформе',
  proxy_unhealthy: 'Прокси нездоров',
  engagement_collapsed: 'Вовлечённость обрушилась',
  engagement_falling: 'Вовлечённость падает',
  publish_failures: 'Серия неудачных публикаций',
  publish_failure_streak: 'Длинная серия отказов публикации',
  rate_limited: 'Лимит платформы',
  in_warmup: 'Идёт прогрев',
})

function reasonLabel(reason) {
  if (reason.startsWith('unknown:')) {
    return `Сигнал не собран: ${reason.slice('unknown:'.length)}`
  }
  return REASON_LABELS[reason] || reason
}

/**
 * The Account Edition binding is never fabricated: the read model reports
 * it `unavailable` today with a real reason (`account_editions.account_
 * reference` has no canonical fleet-account identifier). A future backend
 * change could report `available` with real `edition_ids`, so both are
 * rendered honestly rather than the column being hardcoded to one text.
 */
function EditionBindingCell({ binding }) {
  if (!binding) return <>—</>
  if (binding.status === 'available') {
    return <>{EDITION_BINDING_LABELS.available}: {(binding.edition_ids || []).join(', ') || '—'}</>
  }
  return (
    <>
      {EDITION_BINDING_LABELS.unavailable}
      {binding.reason ? <span className="v4-row__meta"> · {binding.reason}</span> : null}
    </>
  )
}

/**
 * One canonical account row's real fields -- health/safety/risk (never
 * color alone: `data-health` is decorative, the label text is what says
 * what the state actually is, WCAG 1.4.1, same convention as the legacy
 * table below), freshness, provenance, per-item availability, the honest
 * Account Edition binding, and audit. `onSelect` opens the real detail
 * endpoint for this exact row; it never renders a locally-guessed detail.
 */
function AccountRow({ account, onSelect }) {
  return (
    <tr data-health={account.health} data-safety={account.safety}>
      <td style={{ whiteSpace: 'normal' }}>
        {account.display_name || account.account_id}
        <span className="v4-row__meta"> · {account.platform}</span>
      </td>
      <td>{ACCOUNT_STATUS_LABELS[account.status] || account.status}</td>
      <td>{HEALTH_LABELS[account.health] || account.health}</td>
      <td>{SAFETY_LABELS[account.safety] || account.safety}</td>
      <td>{RISK_CLASS_LABELS[account.risk_class] || account.risk_class}</td>
      <td>{account.publishable ? 'да' : 'нет'}</td>
      <td style={{ whiteSpace: 'normal' }}>{(account.health_reasons || []).map(reasonLabel).join('; ') || '—'}</td>
      <td>{FRESHNESS_LABELS[account.freshness] || account.freshness}</td>
      <td>{PROVENANCE_LABELS[account.provenance] || account.provenance}</td>
      <td>{AVAILABILITY_LABELS[account.availability] || account.availability}</td>
      <td>
        <EditionBindingCell binding={account.edition_binding} />
      </td>
      {onSelect ? (
        <td>
          <button type="button" className="v4-decision" onClick={() => onSelect(account.account_id)}>
            Подробнее
          </button>
        </td>
      ) : null}
    </tr>
  )
}

/**
 * The real detail read (`get_account`) rendered exactly as returned --
 * including the fields the list table has no room for: numeric
 * `health_score`, the row's `version`, `created_at`/`updated_at`, and the
 * append-only audit entry (`actor_id`/`occurred_at`/`source`).
 */
function AccountDetailCard({ detail }) {
  if (!detail) return null
  return (
    <Card title="Детали аккаунта" hint="Реальный detail-эндпоинт, не производная от строки списка">
      <Envelope value={detail}>
        {data => {
          const item = data && data.item
          if (!item) return <Empty>Аккаунт не найден в этом проекте.</Empty>
          return (
            <ul className="v4-list">
              <li className="v4-row">
                <span className="v4-row__title">{item.display_name || item.account_id}</span>
                <span className="v4-row__spacer" />
                <span className="v4-row__meta">{item.platform}</span>
              </li>
              <li className="v4-row">
                <span className="v4-row__meta">Статус: {ACCOUNT_STATUS_LABELS[item.status] || item.status}</span>
                <span className="v4-row__spacer" />
                <span className="v4-row__meta">
                  Здоровье: {HEALTH_LABELS[item.health] || item.health} · Режим: {SAFETY_LABELS[item.safety] || item.safety}
                </span>
              </li>
              <li className="v4-row">
                <span className="v4-row__meta">Риск: {RISK_CLASS_LABELS[item.risk_class] || item.risk_class}</span>
                <span className="v4-row__spacer" />
                <span className="v4-row__meta">Health score: {item.health_score ?? '—'}</span>
              </li>
              <li className="v4-row">
                <span className="v4-row__meta">Публикует: {item.publishable ? 'да' : 'нет'}</span>
                <span className="v4-row__spacer" />
                <span className="v4-row__meta">Версия: {item.version}</span>
              </li>
              <li className="v4-row">
                <span className="v4-row__meta">
                  Свежесть: {FRESHNESS_LABELS[item.freshness] || item.freshness} · Provenance: {PROVENANCE_LABELS[item.provenance] || item.provenance}
                </span>
              </li>
              <li className="v4-row">
                <span className="v4-row__meta">
                  Account Edition: <EditionBindingCell binding={item.edition_binding} />
                </span>
              </li>
              <li className="v4-row">
                <span className="v4-row__meta">
                  Аудит: {item.audit ? `${item.audit.source} · ${item.audit.actor_id || '—'} · ${item.audit.occurred_at || '—'}` : '—'}
                </span>
              </li>
              <li className="v4-row">
                <span className="v4-row__meta">
                  Создан: {item.created_at || '—'} · Обновлён: {item.updated_at || '—'}
                </span>
              </li>
            </ul>
          )
        }}
      </Envelope>
    </Card>
  )
}

/**
 * Canonical Account Edition binding read (`get_binding`, PR #172) for the
 * currently-selected account -- a distinct row from the passive summary in
 * the tables above. Honest states (loading/empty/unavailable/error) come
 * straight from `StateBlock` via `Envelope` with the server's own reason;
 * only the ready/partial branch below renders the real fields, and
 * `account_edition_id` is always labelled as exactly that, never as an
 * `account_reference`.
 */
function AccountEditionBindingCard({ binding }) {
  return (
    <Card
      title="Account Edition — текущая привязка"
      hint="Канонический account_edition_bindings (PR #172) -- отдельно от сводной колонки выше"
    >
      <Envelope value={binding}>
        {data => {
          const item = data && data.item
          if (!item) return <Empty>Активной привязки нет.</Empty>
          return (
            <ul className="v4-list">
              <li className="v4-row">
                <span className="v4-row__meta">ID привязки: {item.binding_id}</span>
                <span className="v4-row__spacer" />
                <span className="v4-row__meta">Состояние: {BINDING_STATE_LABELS[item.state] || item.state}</span>
              </li>
              <li className="v4-row">
                <span className="v4-row__meta">Account Edition ID: {item.account_edition_id}</span>
                <span className="v4-row__spacer" />
                <span className="v4-row__meta">Версия: {item.version}</span>
              </li>
              <li className="v4-row">
                <span className="v4-row__meta">
                  Создана: {item.created_at || '—'} · Обновлена: {item.updated_at || '—'}
                </span>
              </li>
            </ul>
          )
        }}
      </Envelope>
    </Card>
  )
}

function BindOutcomeMessage({ outcome }) {
  if (!outcome) return null
  if (outcome.state === 'sending') {
    return (
      <p className="v4-row__meta" role="status" aria-live="polite">
        Отправка…
      </p>
    )
  }
  if (outcome.state === 'succeeded') {
    return (
      <p className="v4-row__meta" role="status" aria-live="polite" data-outcome="succeeded">
        Привязка выполнена: {(outcome.item && outcome.item.account_edition_id) || '—'}, версия{' '}
        {outcome.item && Number.isFinite(outcome.item.version) ? outcome.item.version : '—'}.
      </p>
    )
  }
  if (outcome.state === 'conflict') {
    return (
      <p className="v4-row__meta" role="alert" data-outcome="conflict">
        Конфликт версии: <code>{outcome.reason}</code>
      </p>
    )
  }
  if (outcome.state === 'denied') {
    return (
      <p className="v4-row__meta" role="alert" data-outcome="denied">
        Backend отклонил привязку: <code>{outcome.reason}</code>
      </p>
    )
  }
  return (
    <p className="v4-row__meta" role="alert" data-outcome="failed">
      Не удалось привязать: <code>{outcome.reason}</code>
    </p>
  )
}

function UnbindOutcomeMessage({ outcome }) {
  if (!outcome) return null
  if (outcome.state === 'sending') {
    return (
      <p className="v4-row__meta" role="status" aria-live="polite">
        Отправка…
      </p>
    )
  }
  if (outcome.state === 'succeeded') {
    return (
      <p className="v4-row__meta" role="status" aria-live="polite" data-outcome="succeeded">
        Отвязка выполнена.
      </p>
    )
  }
  if (outcome.state === 'conflict') {
    return (
      <p className="v4-row__meta" role="alert" data-outcome="conflict">
        Конфликт версии: <code>{outcome.reason}</code>
      </p>
    )
  }
  if (outcome.state === 'denied') {
    return (
      <p className="v4-row__meta" role="alert" data-outcome="denied">
        Backend отклонил отвязку: <code>{outcome.reason}</code>
      </p>
    )
  }
  return (
    <p className="v4-row__meta" role="alert" data-outcome="failed">
      Не удалось отвязать: <code>{outcome.reason}</code>
    </p>
  )
}

/**
 * Owner-only bind/unbind for the canonical Account Edition binding (`bind`/
 * `unbind`, PR #172). The parent only ever mounts this when the real
 * workspace role read already says `owner`; the server's own 403
 * `owner_required` remains the actual gate. Send-then-re-read is the
 * caller's job (`V4Root.jsx`): this form never applies its own outcome
 * optimistically, it only shows what the server returned. Unbind always
 * uses the currently-known active item's own `account_edition_id`/
 * `version` -- never a separately-typed value -- so it can only ever target
 * the binding actually on screen.
 */
function AccountEditionBindingForm({ binding, onBind, onUnbind, bindOutcome, unbindOutcome }) {
  const [accountEditionId, setAccountEditionId] = useState('')
  const [expectedVersion, setExpectedVersion] = useState('')

  const currentItem = binding && binding.state === DataState.READY && binding.data ? binding.data.item : null
  const bindBusy = Boolean(bindOutcome && bindOutcome.state === 'sending')
  const unbindBusy = Boolean(unbindOutcome && unbindOutcome.state === 'sending')
  const validEditionId = UUID_PATTERN.test(accountEditionId.trim())

  return (
    <div className="v4-grid" style={{ gap: '1rem' }}>
      {onBind ? (
        <form
          aria-busy={bindBusy ? 'true' : 'false'}
          onSubmit={event => {
            event.preventDefault()
            if (bindBusy || !validEditionId) return
            const trimmedVersion = expectedVersion.trim()
            onBind(accountEditionId.trim(), trimmedVersion ? Number(trimmedVersion) : null)
          }}
        >
          <div className="v4-thread__composer">
            <Field label="Account Edition ID (для привязки)">
              <input
                className="v4-thread__input"
                type="text"
                value={accountEditionId}
                onChange={event => setAccountEditionId(event.target.value)}
                placeholder="00000000-0000-0000-0000-000000000000"
                disabled={bindBusy}
              />
            </Field>
            <Field label="Ожидаемая версия (необязательно)">
              <input
                className="v4-thread__input"
                type="number"
                min="1"
                step="1"
                value={expectedVersion}
                onChange={event => setExpectedVersion(event.target.value)}
                disabled={bindBusy}
              />
            </Field>
          </div>
          <div className="v4-thread__composer">
            <button
              type="submit"
              className="v4-thread__send"
              disabled={bindBusy || !validEditionId}
              aria-busy={bindBusy ? 'true' : 'false'}
            >
              Привязать
            </button>
          </div>
          <BindOutcomeMessage outcome={bindOutcome} />
        </form>
      ) : null}

      {onUnbind ? (
        <form
          aria-busy={unbindBusy ? 'true' : 'false'}
          onSubmit={event => {
            event.preventDefault()
            if (unbindBusy || !currentItem) return
            onUnbind(currentItem.account_edition_id, currentItem.version)
          }}
        >
          <div className="v4-thread__composer">
            <button
              type="submit"
              className="v4-thread__send"
              disabled={unbindBusy || !currentItem}
              aria-busy={unbindBusy ? 'true' : 'false'}
            >
              {currentItem ? `Отвязать текущую (${currentItem.account_edition_id})` : 'Отвязать (нет активной привязки)'}
            </button>
          </div>
          <UnbindOutcomeMessage outcome={unbindOutcome} />
        </form>
      ) : null}
    </div>
  )
}

export default function AccountFleet({
  fleet = null,
  summary = null,
  accounts = null,
  accountsSummary = null,
  accountDetail = null,
  onSelectAccount = null,
  editionBinding = null,
  editionRole = null,
  onBindEdition = null,
  onUnbindEdition = null,
  bindEditionOutcome = null,
  unbindEditionOutcome = null,
}) {
  const [selectedAccountId, setSelectedAccountId] = useState(null)

  function selectAccount(accountId) {
    setSelectedAccountId(accountId)
    if (onSelectAccount) onSelectAccount(accountId)
  }

  return (
    <div className="v4-grid">
      <Card title="Сводка по флоту">
        <Envelope value={summary}>
          {data => {
            if (!data) return null
            return (
              <ul className="v4-stats">
                <li className="v4-stat">
                  <span className="v4-stat__label">Всего аккаунтов</span>
                  <span className="v4-stat__value">{data.total ?? 0}</span>
                </li>
                <li className="v4-stat">
                  <span className="v4-stat__label">Могут публиковать</span>
                  <span className="v4-stat__value">{data.publishable ?? 0}</span>
                </li>
                <li className="v4-stat">
                  <span className="v4-stat__label">Требуют внимания</span>
                  <span className="v4-stat__value">{data.needs_attention ?? 0}</span>
                </li>
                <li className="v4-stat">
                  <span className="v4-stat__label">В прогреве</span>
                  <span className="v4-stat__value">{data.warming ?? 0}</span>
                </li>
              </ul>
            )
          }}
        </Envelope>
      </Card>

      <Card title="Аккаунты" wide hint="Причина решения показана рядом с состоянием">
        <Envelope value={fleet}>
          {data => {
            const legacyAccounts = (data && data.accounts) || []
            if (!legacyAccounts.length) return <Empty>Аккаунтов нет.</Empty>
            return (
              <div className="v4-table-wrap">
                <table className="v4-table">
                  <thead>
                    <tr>
                      <th scope="col">Аккаунт</th>
                      <th scope="col">Проект</th>
                      <th scope="col">Здоровье</th>
                      <th scope="col">Режим</th>
                      <th scope="col">Публикует</th>
                      <th scope="col">Почему</th>
                    </tr>
                  </thead>
                  <tbody>
                    {legacyAccounts.map(account => (
                      <tr key={account.account_id} data-health={account.health}>
                        <td>{account.account_id}</td>
                        <td>{account.project_id}</td>
                        <td>{HEALTH_LABELS[account.health] || account.health}</td>
                        <td>{SAFETY_LABELS[account.safety] || account.safety}</td>
                        <td>{account.publishable ? 'да' : 'нет'}</td>
                        <td style={{ whiteSpace: 'normal' }}>
                          {(account.reasons || []).map(reasonLabel).join('; ') || '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          }}
        </Envelope>
      </Card>

      <Card title="Сводка по флоту (canonical)" hint="list_accounts, PR #166 -- реальные счётчики ready/partial/unavailable">
        <Envelope value={accountsSummary}>
          {data => {
            if (!data) return null
            return (
              <ul className="v4-stats">
                <li className="v4-stat">
                  <span className="v4-stat__label">Всего аккаунтов</span>
                  <span className="v4-stat__value">{data.total ?? 0}</span>
                </li>
                <li className="v4-stat">
                  <span className="v4-stat__label">Полные данные</span>
                  <span className="v4-stat__value">{data.ready ?? 0}</span>
                </li>
                <li className="v4-stat">
                  <span className="v4-stat__label">Частичные данные</span>
                  <span className="v4-stat__value">{data.partial ?? 0}</span>
                </li>
                <li className="v4-stat">
                  <span className="v4-stat__label">Недоступно</span>
                  <span className="v4-stat__value">{data.unavailable ?? 0}</span>
                </li>
              </ul>
            )
          }}
        </Envelope>
      </Card>

      <Card
        title="Аккаунты проекта (canonical)"
        wide
        hint="Реальный typed list — health/safety/risk/freshness/provenance/availability/Account Edition"
      >
        <Envelope value={accounts}>
          {data => {
            const items = (data && data.items) || []
            if (!items.length) return <Empty>Аккаунтов нет.</Empty>
            return (
              <div className="v4-table-wrap">
                <table className="v4-table">
                  <thead>
                    <tr>
                      <th scope="col">Аккаунт</th>
                      <th scope="col">Статус</th>
                      <th scope="col">Здоровье</th>
                      <th scope="col">Режим</th>
                      <th scope="col">Риск</th>
                      <th scope="col">Публикует</th>
                      <th scope="col">Почему</th>
                      <th scope="col">Свежесть</th>
                      <th scope="col">Provenance</th>
                      <th scope="col">Данные</th>
                      <th scope="col">Account Edition</th>
                      {onSelectAccount ? <th scope="col">Действие</th> : null}
                    </tr>
                  </thead>
                  <tbody>
                    {items.map(account => (
                      <AccountRow key={account.account_id} account={account} onSelect={onSelectAccount ? selectAccount : null} />
                    ))}
                  </tbody>
                </table>
              </div>
            )
          }}
        </Envelope>
      </Card>

      {selectedAccountId ? <AccountDetailCard detail={accountDetail} /> : null}

      {selectedAccountId ? <AccountEditionBindingCard binding={editionBinding} /> : null}

      {selectedAccountId && (onBindEdition || onUnbindEdition) ? (
        <Card
          title="Управление привязкой Account Edition"
          hint="bind/unbind, PR #172 -- доступно только владельцу воркспейса; сначала отправка, затем повторное чтение"
        >
          {editionRole === 'owner' ? (
            <AccountEditionBindingForm
              binding={editionBinding}
              onBind={onBindEdition}
              onUnbind={onUnbindEdition}
              bindOutcome={bindEditionOutcome}
              unbindOutcome={unbindEditionOutcome}
            />
          ) : (
            <p className="v4-row__meta" role="status">
              {editionRole
                ? `Недоступно для вашей роли (${editionRole}): привязку/отвязку Account Edition может выполнять только владелец воркспейса.`
                : 'Недоступно: роль в текущем воркспейсе ещё не подтверждена backend — форма привязки скрыта, пока роль не известна.'}
            </p>
          )}
        </Card>
      ) : null}
    </div>
  )
}
