import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../App'
import { resetMockStore } from '../api'

function renderWithMockApi(initialEntries: string[]) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
      },
    },
  })

  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={initialEntries}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Dashboard & Claims Queue (Mock API Mode)', () => {
  beforeEach(() => {
    vi.stubEnv('VITE_USE_MOCK_API', 'true')
    resetMockStore()
  })

  afterEach(() => {
    vi.unstubAllEnvs()
    vi.restoreAllMocks()
  })

  it('renders Dashboard summary metrics, recent claims, and mock API badge', async () => {
    renderWithMockApi(['/'])

    await waitFor(() => {
      expect(screen.getByText('Frontend Mock API')).toBeInTheDocument()
    })

    const summary = screen.getByLabelText('Dashboard summary metrics')
    expect(within(summary).getByText('Total Claims')).toBeInTheDocument()
    expect(within(summary).getByText('6')).toBeInTheDocument()
    expect(within(summary).getByText('Pending Assessments')).toBeInTheDocument()
    expect(within(summary).getByText('2')).toBeInTheDocument()
    expect(within(summary).getByText('Completed Assessments')).toBeInTheDocument()
    expect(within(summary).getByText('Claims Requiring Attention')).toBeInTheDocument()
    expect(within(summary).getAllByText('3').length).toBeGreaterThanOrEqual(2)

    const recentSection = screen.getByLabelText('Recent claims')
    expect(
      within(recentSection).getByText('SYN-CLM-2026-103'),
    ).toBeInTheDocument()
  })

  it('filters Claims Queue by status and search query and navigates to workspace', async () => {
    renderWithMockApi(['/claims'])

    const queue = screen.getByLabelText('Claims queue')
    await waitFor(() => {
      expect(within(queue).getByText('SYN-CLM-2026-101')).toBeInTheDocument()
    })

    fireEvent.click(within(queue).getByRole('tab', { name: /Failed/i }))
    expect(within(queue).queryByText('SYN-CLM-2026-101')).not.toBeInTheDocument()
    expect(within(queue).getByText('SYN-CLM-2026-105')).toBeInTheDocument()

    fireEvent.click(within(queue).getByRole('tab', { name: /^All/i }))
    const searchInput = within(queue).getByLabelText('Search claims')
    fireEvent.change(searchInput, { target: { value: 'Horizon' } })
    expect(within(queue).getByText('SYN-CLM-2026-104')).toBeInTheDocument()
    expect(within(queue).queryByText('SYN-CLM-2026-101')).not.toBeInTheDocument()

    fireEvent.click(within(queue).getByRole('link', { name: /Open/i }))
    await waitFor(() => {
      expect(
        screen.getByText(/Upload Synthetic Claim Document/i),
      ).toBeInTheDocument()
    })
    expect(screen.getByText('SYN-CLM-2026-104')).toBeInTheDocument()
  })
})
