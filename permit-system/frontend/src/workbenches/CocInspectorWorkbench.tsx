import { useTranslation } from 'react-i18next'
import DecisionWorkbench from './DecisionWorkbench'
import InspectionFindingsForm from './InspectionFindingsForm'

/** CoC Verification & Sign-Off: record on-site findings, then issue or refuse the Certificate of Conformity. */
export default function CocInspectorWorkbench() {
  const { t } = useTranslation()
  return (
    <DecisionWorkbench
      title={t('coc.title')}
      gateStates={['COC_REQUESTED', 'COC_INSPECTION']}
      allowedDecisions={['ISSUE_COC', 'REFUSE_COC']}
      extra="deviations"
      renderExtras={(detail, reload) => {
        const insp = detail.inspections?.find((i) => i.inspection_type === 'COC_FINAL' && i.outcome === 'SCHEDULED')
        if (!insp) return null
        return (
          <div className="space-y-2">
            <h3 className="font-semibold">{t('coc.findings')}</h3>
            <InspectionFindingsForm
              key={insp.id}
              caseId={detail.id}
              inspection={insp}
              outcomes={['PASSED', 'DEVIATIONS_FOUND']}
              photoDocType="AS_BUILT_PHOTO"
              allowDeviations
              onDone={() => void reload()}
            />
          </div>
        )
      }}
    />
  )
}
