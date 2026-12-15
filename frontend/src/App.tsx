import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from './components/AppShell'
import { ClaimsQueuePage } from './pages/ClaimsQueuePage'
import { ClaimWorkspacePage } from './pages/ClaimWorkspacePage'
import { DashboardPage } from './pages/DashboardPage'
import { EditClaimPage } from './pages/EditClaimPage'
import { NewClaimPage } from './pages/NewClaimPage'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: 1,
    },
  },
})

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/claims" element={<ClaimsQueuePage />} />
        <Route path="/claims/new" element={<NewClaimPage />} />
        <Route path="/claims/:claimId/edit" element={<EditClaimPage />} />
        <Route path="/claims/:claimId" element={<ClaimWorkspacePage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </QueryClientProvider>
  )
}

export default App
