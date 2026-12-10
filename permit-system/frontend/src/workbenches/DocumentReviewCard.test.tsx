import { fireEvent, render, screen, within } from '@testing-library/react'
import { useState } from 'react'
import { describe, expect, it } from 'vitest'
import '../i18n'
import type { DocumentReview } from '../api/types'
import DocumentReviewCard, { toQuestionReviews, type ReviewDraft } from './DocumentReviewCard'

const review: DocumentReview = {
  case_id: 'c1',
  question_source: 'default',
  counts: { PASS: 1, FAIL: 1, NEEDS_OFFICER: 1 },
  officer_reviews: [],
  questions: [
    {
      question_id: 'Q-LOT', text: { en: 'Does the lot number match?' }, check: 'match', status: 'FAIL', reason: 'MISMATCH',
      answer: 'L9', expected: 'L5', confidence: 0.95, rule_evidence: [],
      document_evidence: [{ document_id: 'd1', doc_type: 'SURVEY_PLAN', excerpt: 'Lot 9', page: 1 }],
      regulation_evidence: { available: false, reason: 'NOT_CONFIGURED', passages: [], insufficient_evidence: true },
    },
    {
      question_id: 'Q-SETBACKS', text: { en: 'Do setbacks meet the minimum?' }, check: 'rule', status: 'PASS', reason: 'RULE_PASS',
      confidence: 1, document_evidence: [],
      rule_evidence: [{ rule_id: 'zoning_setbacks.RES-1.front_min_m', clause: 'zoning_setbacks.RES-1', required_value: 3, proposed_value: 4, status: 'PASS' }],
      regulation_evidence: {
        available: true, insufficient_evidence: true,
        passages: [{ text: 'Rear space of not less than 3.0 m.', document_title: 'Planning Regs', section_number: '12', page_number: 4, verification_status: 'unverified', source_url: 'https://example.invalid/r' }],
      },
    },
    {
      question_id: 'Q-ACCESS', text: { en: 'Is there road access?' }, check: 'yes_no', status: 'NEEDS_OFFICER', reason: 'LOW_CONFIDENCE',
      answer: 'yes', expected: 'yes', confidence: 0.5, document_evidence: [], rule_evidence: [], regulation_evidence: null,
    },
  ],
}

function Harness({ onDraft }: { onDraft?: (d: ReviewDraft) => void }) {
  const [draft, setDraft] = useState<ReviewDraft>({})
  return <DocumentReviewCard review={review} draft={draft} onChange={(d) => (setDraft(d), onDraft?.(d))} />
}

describe('DocumentReviewCard', () => {
  it('shows each answer with its status, values and evidence', () => {
    render(<Harness />)
    expect(screen.getByTestId('review-counts')).toHaveTextContent('1 passed · 1 failed · 1 need your check')
    expect(screen.getByTestId('review-status-Q-LOT')).toHaveTextContent('Fail')
    const lot = screen.getByTestId('review-row-Q-LOT')
    expect(lot).toHaveTextContent('Document differs from the declared value')
    expect(lot).toHaveTextContent('L9')
    expect(lot).toHaveTextContent('L5')
    expect(lot).toHaveTextContent('Lot 9')
    expect(screen.getByTestId('review-regulations-Q-LOT')).toHaveTextContent('The regulation library is not connected.')
    // unverified regulation passages are labelled as leads, not law
    const reg = screen.getByTestId('review-regulations-Q-SETBACKS')
    expect(reg).toHaveTextContent('Planning Regs § 12')
    expect(reg).toHaveTextContent('Unverified source')
    expect(reg).toHaveTextContent('None of these passages comes from a verified source')
    expect(within(reg).getByRole('link')).toHaveAttribute('href', 'https://example.invalid/r')
    expect(screen.getByTestId('review-status-Q-ACCESS')).toHaveTextContent('Needs your check')
    expect(screen.getByText(/standard questions/)).toBeInTheDocument()
  })

  it('collects the officer confirm / override and requires a reason for an override', () => {
    let latest: ReviewDraft = {}
    render(<Harness onDraft={(d) => (latest = d)} />)
    fireEvent.click(within(screen.getByTestId('review-row-Q-SETBACKS')).getByLabelText('Agree'))
    fireEvent.click(within(screen.getByTestId('review-row-Q-LOT')).getByLabelText('Override'))
    expect(toQuestionReviews(latest).valid).toBe(false) // override without a reason
    fireEvent.change(screen.getByTestId('review-note-Q-LOT'), { target: { value: 'too short' } })
    expect(toQuestionReviews(latest).valid).toBe(false)
    fireEvent.change(screen.getByTestId('review-note-Q-LOT'), { target: { value: 'Lot 9 is a typing error on the plan.' } })
    const out = toQuestionReviews(latest)
    expect(out.valid).toBe(true)
    expect(out.reviews).toEqual([
      { question_id: 'Q-SETBACKS', agrees: true, note: '' },
      { question_id: 'Q-LOT', agrees: false, note: 'Lot 9 is a typing error on the plan.' },
    ])
    // questions that need the officer are worded as the officer's own check
    expect(within(screen.getByTestId('review-row-Q-ACCESS')).getByLabelText('Checked: satisfactory')).toBeInTheDocument()
  })

  it('shows saved officer responses read-only once the inspection is recorded', () => {
    render(<DocumentReviewCard review={{ ...review, officer_reviews: [{ question_id: 'Q-LOT', agrees: false, note: 'Typing error on the plan.' }] }} />)
    expect(screen.getByTestId('review-saved-Q-LOT')).toHaveTextContent('Override — Typing error on the plan.')
    expect(screen.queryByLabelText('Agree')).not.toBeInTheDocument()
  })
})
