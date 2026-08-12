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
 * contract for account status, so nothing here writes anything. Account
 * Edition binding is real data too, not a placeholder: the backend itself
 * reports it as unavailable today (`account_editions.account_reference`
 * has no canonical fleet-account identifier), and this screen shows that
 * exact honest state rather than inventing a relationship.
 */
import { useState } from 'react'
import { Envelope } from '../states'
import { Card, Empty } from '../ui'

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
  token_expiring: 'Токен истекает',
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

export default function AccountFleet({
  fleet = null,
  summary = null,
  accounts = null,
  accountsSummary = null,
  accountDetail = null,
  onSelectAccount = null,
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
    </div>
  )
}
