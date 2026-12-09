import { useTranslation } from 'react-i18next'
import DecisionWorkbench from './DecisionWorkbench'

/** DS Entitlement Verification Queue (scoped slice served by the API). */
export default function DsLandOfficerWorkbench() {
  const { t } = useTranslation()
  return (
    <DecisionWorkbench
      title={t('ds.title')}
      gateStates={['ENTITLEMENT_CHECK']}
      allowedDecisions={['CONFIRM_ENTITLEMENT', 'REFUSE_ENTITLEMENT', 'REQUEST_INFO']}
    />
  )
}
