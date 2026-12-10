import { useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { endpoints } from '../api/endpoints'
import type { CaseDetail, HumanDecisionResponse, RecordHumanDecisionRequest } from '../api/types'
import type { DecisionExtras } from './HandoverCard'
import { enumLabel } from '../shared/format'
import { ErrorBanner, InfoBanner, Loading, StateBadge, useAsync } from '../shared/ui'
import CaseQueue from './CaseQueue'
import HandoverCard, { type ExtraMode } from './HandoverCard'

interface Props {
  title: string
  gateStates: string[]
  allowedDecisions?: string[]
  extra?: ExtraMode
  /** Extra panels shown under the handover card (clearances, inspections ...). */
  renderExtras?: (detail: CaseDetail, reload: () => Promise<unknown>) => ReactNode
  /** Hook run before the decision is posted (e.g. CoC deviation findings). */
  beforeDecide?: (detail: CaseDetail, req: RecordHumanDecisionRequest, extras: DecisionExtras) => Promise<void>
}

/** Queue + Handover Card + decision form. Shared by the DS, LA authorised, UDA and CoC workbenches. */
export default function DecisionWorkbench({ title, gateStates, allowedDecisions, extra, renderExtras, beforeDecide }: Props) {
  const { t } = useTranslation()
  const [selected, setSelected] = useState<string | null>(null)
  const [refreshKey, setRefreshKey] = useState(0)
  const [result, setResult] = useState<HumanDecisionResponse | null>(null)

  const detail = useAsync(() => (selected ? endpoints.caseDetail(selected) : Promise.resolve(null)), [selected, refreshKey])
  const handover = useAsync(() => (selected ? endpoints.handover(selected) : Promise.resolve(null)), [selected, refreshKey])

  const onDecide = async (req: RecordHumanDecisionRequest, extras: DecisionExtras) => {
    if (!selected || !detail.data) return
    try {
      if (beforeDecide) await beforeDecide(detail.data, req, extras)
      const res = await endpoints.decide(selected, req)
      setResult(res)
      setRefreshKey((k) => k + 1)
    } catch (e) {
      setRefreshKey((k) => k + 1) // refresh state_version after a stale/409 response
      throw e
    }
  }

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">{title}</h1>
      <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
        <CaseQueue
          gateStates={gateStates}
          selectedId={selected}
          onSelect={(id) => {
            setSelected(id)
            setResult(null)
          }}
          refreshKey={refreshKey}
        />
        <div className="space-y-4">
          {!selected && <p className="text-sm text-slate-500">{t('queue.selectPrompt')}</p>}
          {result && (
            <InfoBanner>
              <span data-testid="decision-result">
                {t('decision.recorded', { state: enumLabel(t, 'state', result.new_state) })}
                {result.departed_from_recommendation && ` ${t('decision.departureLogged')}`}
                {result.permit_no && ` ${t('decision.permitNo', { no: result.permit_no })}`}
                {result.coc_no && ` ${t('decision.cocNo', { no: result.coc_no })}`}
              </span>
            </InfoBanner>
          )}
          {selected && (detail.loading || handover.loading) && <Loading />}
          {selected && detail.data && (
            <div className="flex items-center gap-2 text-sm text-slate-600">
              <StateBadge state={detail.data.state} />
              <span>{t('common.stateVersion', { v: detail.data.state_version })}</span>
            </div>
          )}
          {selected && <ErrorBanner error={handover.error ?? detail.error} />}
          {selected && handover.data && (
            <HandoverCard
              key={selected}
              pkg={handover.data}
              stateVersion={detail.data?.state_version}
              allowedDecisions={allowedDecisions}
              extra={extra}
              onDecide={onDecide}
            />
          )}
          {selected && detail.data && renderExtras?.(detail.data, () => Promise.resolve(setRefreshKey((k) => k + 1)))}
        </div>
      </div>
    </div>
  )
}
