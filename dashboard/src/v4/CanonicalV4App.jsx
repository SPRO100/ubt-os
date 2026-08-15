/**
 * Dashboard V4 composition.
 *
 * Eleven canonical sections behind one shell. Every section receives typed
 * envelopes and renders its own honest states; this file only decides which
 * section is on screen and hands each one what it was given.
 *
 * It holds no business state. A section with no data shows loading rather
 * than empty, because "we have not heard yet" and "there is nothing" lead an
 * operator to different actions.
 */
import { useMemo } from 'react'
import Shell from './Shell'
import Today from './sections/Today'
import Projects from './sections/Projects'
import StrategyLab from './sections/StrategyLab'
import Approvals from './sections/Approvals'
import ContentPipeline from './sections/ContentPipeline'
import MediaOperations from './sections/MediaOperations'
import ContentCalendar from './sections/ContentCalendar'
import AccountFleet from './sections/AccountFleet'
import ProjectBrain from './sections/ProjectBrain'
import ProfitCenter from './sections/ProfitCenter'
import Reports from './sections/Reports'
import SystemHealth from './sections/SystemHealth'
import { DataState, envelope } from './contracts'

export { SECTIONS, sectionFromHash } from './Shell'

export default function CanonicalV4App({
  data = {},
  handlers = {},
  decision = null,
  recommendationDecision = null,
  createMediaOperationOutcome = null,
  createProjectOutcome = null,
  createCalendarMasterOutcome = null,
  createCalendarOverrideOutcome = null,
  createCalendarTransitionOutcome = null,
  promoteLessonOutcome = null,
  bindAccountEditionOutcome = null,
  unbindAccountEditionOutcome = null,
  createConversionOutcome = null,
  createPayoutOutcome = null,
  createCostOutcome = null,
  createContentCostOutcome = null,
  initialSection = 'today',
}) {
  const pending = useMemo(() => envelope(DataState.LOADING), [])
  const pick = key => data[key] || pending

  const badges = {}
  const attention = data.attention
  if (attention && attention.state === DataState.READY && attention.data) {
    const count = (attention.data.items || []).length
    if (count) badges.approvals = count
  }

  // One honest, compact signal for the whole screen instead of a large
  // per-card banner repeated everywhere: true only when an envelope actually
  // present right now carries isTestOnly=true. Production never sets this --
  // The seeded fixture module is never imported by the production root -- so
  // this is always false outside a test/preview render.
  const demoData = Object.values(data).some(value => value && typeof value === 'object' && value.isTestOnly === true)

  return (
    <Shell
      initialSection={initialSection}
      context={data.context}
      projects={data.projects}
      badges={badges}
      demoData={demoData}
      onSelectProject={handlers.onSelectProject || null}
      onSelectSubproject={handlers.onSelectSubproject || null}
    >
      {section => (
        <>
          {section === 'today' ? (
            <Today
              thread={pick('thread')}
              recommendation={pick('recommendation')}
              recommendationAction={data.recommendationAction || null}
              recommendationDecision={recommendationDecision}
              attention={pick('attention')}
              alerts={pick('alerts')}
              kpi={pick('kpi')}
              evidence={pick('evidence')}
              audit={pick('audit')}
              permissions={data.permissions || null}
              onSend={handlers.onSend || null}
              onApprove={handlers.onApprove || null}
              onRevise={handlers.onRevise || null}
              onReject={handlers.onReject || null}
              onApproveRecommendation={handlers.onApproveRecommendation || null}
              onReviseRecommendation={handlers.onReviseRecommendation || null}
              onRejectRecommendation={handlers.onRejectRecommendation || null}
            />
          ) : null}

          {section === 'projects' ? (
            <Projects
              context={data.context}
              onCreateProject={handlers.onCreateProject || null}
              createProjectOutcome={createProjectOutcome}
            />
          ) : null}

          {section === 'strategy' ? (
            <StrategyLab
              thread={pick('thread')}
              recommendation={pick('recommendation')}
              kind={data.threadKind || 'strategy_lab'}
              onSend={handlers.onSend || null}
              onApprove={handlers.onApprove || null}
              onRevise={handlers.onRevise || null}
              onReject={handlers.onReject || null}
            />
          ) : null}

          {section === 'approvals' ? (
            <Approvals
              pending={pick('attention')}
              alerts={pick('alerts')}
              audit={pick('audit')}
              permissions={data.permissions || null}
              decision={decision}
              onApprove={handlers.onApprove || null}
              onRevise={handlers.onRevise || null}
              onReject={handlers.onReject || null}
            />
          ) : null}

          {section === 'content' ? (
            <ContentPipeline pipeline={pick('pipeline')} calendar={pick('calendar')} />
          ) : null}

          {section === 'media' ? (
            <MediaOperations
              operations={pick('mediaOperations')}
              onCreate={handlers.onCreateMediaOperation || null}
              createOutcome={createMediaOperationOutcome}
            />
          ) : null}

          {section === 'publication-calendar' ? (
            <ContentCalendar
              calendar={pick('publicationCalendar')}
              onCreateMaster={handlers.onCreateCalendarMaster || null}
              createMasterOutcome={createCalendarMasterOutcome}
              onCreateOverride={handlers.onCreateCalendarOverride || null}
              createOverrideOutcome={createCalendarOverrideOutcome}
              onTransition={handlers.onCreateCalendarTransition || null}
              transitionOutcome={createCalendarTransitionOutcome}
            />
          ) : null}

          {section === 'accounts' ? (
            <AccountFleet
              fleet={pick('fleet')}
              summary={pick('fleetSummary')}
              accounts={pick('accountFleetAccounts')}
              accountsSummary={pick('accountFleetSummary')}
              accountDetail={data.accountFleetDetail || null}
              onSelectAccount={handlers.onSelectAccount || null}
              editionBinding={data.accountEditionBinding || null}
              editionRole={data.accountEditionRole || null}
              onBindEdition={handlers.onBindAccountEdition || null}
              onUnbindEdition={handlers.onUnbindAccountEdition || null}
              bindEditionOutcome={bindAccountEditionOutcome}
              unbindEditionOutcome={unbindAccountEditionOutcome}
            />
          ) : null}

          {section === 'brain' ? (
            <ProjectBrain
              knowledge={pick('knowledge')}
              context={pick('knowledgeContext')}
              role={data.knowledgeRole || null}
              gaps={pick('gaps')}
              conflicts={pick('conflicts')}
              runs={pick('brainRuns')}
              onSearchKnowledge={handlers.onSearchKnowledge || null}
              onSearchContext={handlers.onSearchKnowledgeContext || null}
              onPromoteLesson={handlers.onPromoteKnowledgeLesson || null}
              promoteOutcome={promoteLessonOutcome}
            />
          ) : null}

          {section === 'profit' ? (
            <ProfitCenter
              economics={pick('economics')}
              attribution={pick('attribution')}
              rounding={pick('rounding')}
              projectProfitCenter={pick('projectProfitCenter')}
              onSetPeriod={handlers.onSetProfitCenterPeriod || null}
              inputRole={data.economicsInputRole || null}
              onCreateConversion={handlers.onCreateManualConversion || null}
              onCreatePayout={handlers.onCreateManualPayout || null}
              onCreateCost={handlers.onCreateManualCost || null}
              onCreateContentCost={handlers.onCreateManualContentCost || null}
              createConversionOutcome={createConversionOutcome}
              createPayoutOutcome={createPayoutOutcome}
              createCostOutcome={createCostOutcome}
              createContentCostOutcome={createContentCostOutcome}
            />
          ) : null}

          {section === 'reports' ? (
            <Reports reports={pick('reports')} onRequest={handlers.onRequestReport || null} decision={decision} />
          ) : null}

          {section === 'system' ? (
            <SystemHealth
              dependencies={pick('dependencies')}
              integrations={pick('integrations')}
              capabilities={data.capabilities || null}
            />
          ) : null}
        </>
      )}
    </Shell>
  )
}
