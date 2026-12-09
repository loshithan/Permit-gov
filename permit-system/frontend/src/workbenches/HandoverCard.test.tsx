import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import i18n from '../i18n'
import type { HandoverPackage } from '../api/types'
import HandoverCard from './HandoverCard'
import { isRationaleValid, rationaleGateSatisfied, requiresRationale } from './DepartureRationale'

const pkg: HandoverPackage = {
  case_id: '11111111-1111-1111-1111-111111111111',
  case_ref: 'LA-2026-000142',
  state: 'DECISION_PENDING',
  gate_name: 'LA_AUTHORISED_DECISION',
  ruleset_version: '2026.1.0',
  summary: 'Plans comply; one clearance pending.',
  evidence: [{ document_id: 'd1', doc_type: 'SURVEY_PLAN', excerpt_or_finding: 'Lot matches deed' }],
  cited_rules: [{ rule_id: 'R-1', clause: 'Setback clause', status: 'PASS' }],
  agent_recommendation: 'APPROVE',
  confidence_score: 0.87,
  handover_reasons: ['STATUTORY_DECISION_REQUIRED'],
  available_options: ['APPROVE', 'REJECT', 'ESCALATE', 'REQUEST_INFO'],
}

const t = (k: string) => i18n.t(k) as string

function setup(onDecide = vi.fn().mockResolvedValue(undefined)) {
  render(<HandoverCard pkg={pkg} stateVersion={3} onDecide={onDecide} />)
  const submit = screen.getByRole('button', { name: t('decision.submit') })
  const option = (code: string) => screen.getByRole('radio', { name: new RegExp(t(`decision.${code}`)) })
  return { onDecide, submit, option }
}

describe('rationale gate helpers', () => {
  it('requires a rationale on departure or rejection only', () => {
    expect(requiresRationale('APPROVE', 'APPROVE')).toBe(false)
    expect(requiresRationale('ESCALATE', 'APPROVE')).toBe(true)
    expect(requiresRationale('REJECT', 'REJECT')).toBe(true)
    expect(isRationaleValid('         short ')).toBe(false)
    expect(rationaleGateSatisfied('REJECT', 'APPROVE', 'too short')).toBe(false)
    expect(rationaleGateSatisfied('REJECT', 'APPROVE', 'a proper reason')).toBe(true)
  })
})

describe('HandoverCard', () => {
  it('shows the five handover sections', () => {
    setup()
    for (const key of ['handover.summary', 'handover.evidence', 'handover.citedRules', 'handover.recommendation', 'handover.options']) {
      expect(screen.getByText(t(key))).toBeInTheDocument()
    }
    expect(screen.getByTestId('confidence-badge')).toHaveTextContent('87%')
    expect(screen.getByText('R-1')).toBeInTheDocument()
  })

  it('disables submit until a decision is chosen', () => {
    const { submit } = setup()
    expect(submit).toBeDisabled()
  })

  it('allows the recommended decision without a rationale', async () => {
    const { submit, option, onDecide } = setup()
    await userEvent.click(option('APPROVE'))
    expect(submit).toBeEnabled()
    await userEvent.click(submit)
    expect(onDecide).toHaveBeenCalledOnce()
    expect(onDecide.mock.calls[0][0]).toMatchObject({
      gate_name: 'LA_AUTHORISED_DECISION',
      decision: 'APPROVE',
      expected_state_version: 3,
    })
  })

  it('blocks submit when departing from the recommendation without a >=10 char rationale', async () => {
    const { submit, option, onDecide } = setup()
    await userEvent.click(option('ESCALATE'))
    expect(submit).toBeDisabled()

    const box = screen.getByRole('textbox')
    await userEvent.type(box, 'too short') // 9 characters
    expect(submit).toBeDisabled()

    await userEvent.type(box, '!') // 10 characters
    expect(submit).toBeEnabled()

    await userEvent.click(submit)
    expect(onDecide.mock.calls[0][0]).toMatchObject({
      decision: 'ESCALATE',
      rationale: 'too short!',
    })
  })

  it('does not count surrounding whitespace toward the minimum', async () => {
    const { submit, option } = setup()
    await userEvent.click(option('REQUEST_INFO'))
    await userEvent.type(screen.getByRole('textbox'), '   short    ')
    expect(submit).toBeDisabled()
  })

  it('requires a rationale for REJECT even if it matches the recommendation', async () => {
    const onDecide = vi.fn().mockResolvedValue(undefined)
    render(<HandoverCard pkg={{ ...pkg, agent_recommendation: 'REJECT' }} stateVersion={1} onDecide={onDecide} />)
    await userEvent.click(screen.getByRole('radio', { name: new RegExp(t('decision.REJECT')) }))
    expect(screen.getByRole('button', { name: t('decision.submit') })).toBeDisabled()
    await userEvent.type(screen.getByRole('textbox'), 'Setback violation confirmed')
    expect(screen.getByRole('button', { name: t('decision.submit') })).toBeEnabled()
  })

  it('renders the gate in Sinhala when the language changes', async () => {
    await i18n.changeLanguage('si')
    setup()
    expect(screen.getByText(i18n.t('handover.summary'))).toBeInTheDocument()
    expect(i18n.t('handover.summary')).not.toBe('Summary')
  })
})
