import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/lib/api', () => {
  class ApiError extends Error {
    status: number
    retryAfterSeconds?: number
    constructor(status: number, message: string, retryAfterSeconds?: number) {
      super(message)
      this.status = status
      this.retryAfterSeconds = retryAfterSeconds
    }
  }
  return { ApiError, api: vi.fn(), saveText: vi.fn() }
})

import { api } from '@/lib/api'
import { Rights } from './Rights'

const reply = {
  mode: 'answer',
  jurisdiction: 'pakistan',
  selected_jurisdiction: 'Punjab',
  message: 'The retrieved law addresses this question.',
  follow_up_questions: [],
  rights: [{ statement: 'A source-backed right applies.', source_labels: ['S1'] }],
  next_steps: [],
  sources: {
    S1: {
      title: 'The Punjab Act',
      source_url: 'https://punjablaws.punjab.gov.pk/test',
      source_type: 'indexed_corpus',
      source_jurisdiction: 'Punjab',
      official_source_name: 'Punjab Laws Portal',
      section_number: 'Section 10',
      verification_status: 'official_text_found',
      amendment_status: 'unverified',
      repeal_status: 'unverified',
      last_verification_date: '2026-12-25',
      passage: 'The official text passage.',
    },
  },
  live_research: {
    status: 'unavailable',
    message: 'Live legal research is unavailable.',
    sources: [],
    official_portals: [],
  },
}

describe('Know Your Rights jurisdiction flow', () => {
  afterEach(cleanup)

  beforeEach(() => {
    vi.mocked(api).mockReset()
  })

  it('requires jurisdiction selection before a question can be sent', () => {
    render(<Rights />)
    fireEvent.change(screen.getByLabelText('Your message'), { target: { value: 'My employer terminated me' } })
    fireEvent.submit(screen.getByLabelText('Your message').closest('form')!)
    expect(screen.getByText('Select a jurisdiction before asking a legal question.')).toBeInTheDocument()
    expect(api).not.toHaveBeenCalled()
  })

  it('passes the selected jurisdiction and displays indexed source status', async () => {
    vi.mocked(api).mockResolvedValue(reply)
    render(<Rights />)
    fireEvent.change(screen.getByLabelText('Jurisdiction'), { target: { value: 'Punjab' } })
    fireEvent.change(screen.getByLabelText('Your message'), { target: { value: 'My employer terminated me' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    await waitFor(() => expect(api).toHaveBeenCalledWith('/api/rights/chat', expect.objectContaining({
      body: expect.objectContaining({ jurisdiction: 'Punjab' }),
    })))
    expect(await screen.findByText('Indexed corpus')).toBeInTheDocument()
    expect(screen.getByText('Official text found')).toBeInTheDocument()
    expect(screen.getByText('Selected jurisdiction: Punjab')).toBeInTheDocument()
  })
})
