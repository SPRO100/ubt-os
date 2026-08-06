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
 */
import { Envelope } from '../states'
import { Card, Empty } from '../ui'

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

export default function AccountFleet({ fleet = null, summary = null }) {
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
            const accounts = (data && data.accounts) || []
            if (!accounts.length) return <Empty>Аккаунтов нет.</Empty>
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
                    {accounts.map(account => (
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
    </div>
  )
}
