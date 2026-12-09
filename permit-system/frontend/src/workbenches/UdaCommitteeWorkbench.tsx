import { useTranslation } from 'react-i18next'
import DecisionWorkbench from './DecisionWorkbench'

/** UDA Escalation & Committee Workbench: approve (with conditions), reject, or return for information. */
export default function UdaCommitteeWorkbench() {
  const { t } = useTranslation()
  return (
    <DecisionWorkbench
      title={t('uda.title')}
      gateStates={['ESCALATED_TO_UDA', 'UDA_DECISION']}
      allowedDecisions={['APPROVE', 'REJECT', 'REQUEST_INFO']}
      extra="conditions"
    />
  )
}
