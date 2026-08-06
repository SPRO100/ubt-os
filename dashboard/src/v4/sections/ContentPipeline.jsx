/**
 * Content pipeline and publication calendar.
 *
 * The pipeline follows the canonical lineage — blueprint, master, revision,
 * platform variant, account edition — because that is what the core models.
 * Showing the stage an item is at is more useful than a percentage: the stage
 * says what has to happen next.
 *
 * The calendar shows planned publications. Nothing here publishes; the
 * dashboard displays what the server scheduled and never initiates it.
 */
import { Envelope } from '../states'
import { Card, Empty } from '../ui'

const STAGE_LABELS = Object.freeze({
  blueprint: 'Блюпринт',
  master: 'Мастер',
  revision: 'Правка',
  platform_variant: 'Вариант под платформу',
  account_edition: 'Издание под аккаунт',
})

const STAGE_ORDER = Object.freeze(['blueprint', 'master', 'revision', 'platform_variant', 'account_edition'])

const MODERATION_LABELS = Object.freeze({
  not_requested: 'Не запрашивалась',
  pending: 'На проверке',
  passed: 'Пройдена',
  rejected: 'Отклонена',
  needs_review: 'Нужен человек',
  unknown: 'Неизвестно',
})

export default function ContentPipeline({ pipeline = null, calendar = null }) {
  return (
    <div className="v4-grid">
      <Card title="Конвейер контента" wide hint="Blueprint → Master → Revision → Variant → Edition">
        <Envelope value={pipeline}>
          {data => {
            const byStage = (data && data.by_stage) || {}
            const items = (data && data.items) || []
            return (
              <>
                <ul className="v4-stats">
                  {STAGE_ORDER.map(stage => (
                    <li key={stage} className="v4-stat" data-stage={stage}>
                      <span className="v4-stat__label">{STAGE_LABELS[stage]}</span>
                      <span className="v4-stat__value">{byStage[stage] ?? 0}</span>
                    </li>
                  ))}
                </ul>

                {items.length ? (
                  <div className="v4-table-wrap">
                    <table className="v4-table">
                      <thead>
                        <tr>
                          <th scope="col">Материал</th>
                          <th scope="col">Стадия</th>
                          <th scope="col">Модерация</th>
                          <th scope="col">Проект</th>
                        </tr>
                      </thead>
                      <tbody>
                        {items.map(item => (
                          <tr key={item.artifact_id}>
                            <td>{item.title || item.artifact_id}</td>
                            <td>{STAGE_LABELS[item.stage] || item.stage}</td>
                            <td>{MODERATION_LABELS[item.moderation] || item.moderation}</td>
                            <td>{item.project_id}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <Empty>В конвейере пусто.</Empty>
                )}
              </>
            )
          }}
        </Envelope>
      </Card>

      <Card title="Календарь публикаций" wide hint="Дашборд показывает план, но ничего не публикует">
        <Envelope value={calendar}>
          {data => {
            const slots = (data && data.slots) || []
            if (!slots.length) return <Empty>Запланированных публикаций нет.</Empty>
            return (
              <div className="v4-table-wrap">
                <table className="v4-table">
                  <thead>
                    <tr>
                      <th scope="col">Когда</th>
                      <th scope="col">Аккаунт</th>
                      <th scope="col">Платформа</th>
                      <th scope="col">Материал</th>
                      <th scope="col">Состояние</th>
                    </tr>
                  </thead>
                  <tbody>
                    {slots.map(slot => (
                      <tr key={slot.slot_id}>
                        <td>
                          <time dateTime={slot.scheduled_at}>{slot.scheduled_at}</time>
                        </td>
                        <td>{slot.account_id}</td>
                        <td>{slot.platform}</td>
                        <td>{slot.artifact_id || '—'}</td>
                        <td>{slot.state}</td>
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
