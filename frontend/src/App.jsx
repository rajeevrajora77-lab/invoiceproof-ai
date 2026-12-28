import { Navigate, Route, Routes } from 'react-router'

import AppShell from './components/layout/AppShell'
import { AuthProvider } from './context/AuthContext'
import LoginPage from './pages/LoginPage'
import NewTransactionPage from './pages/NewTransactionPage'
import RegisterPage from './pages/RegisterPage'
import TransactionPage from './pages/TransactionPage'
import TransactionsPage from './pages/TransactionsPage'
import { ProtectedRoute, PublicOnlyRoute } from './routes/guards'

export default function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route element={<PublicOnlyRoute />}>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
        </Route>
        <Route element={<ProtectedRoute />}>
          <Route element={<AppShell />}>
            <Route path="/transactions" element={<TransactionsPage />} />
            <Route path="/transactions/new" element={<NewTransactionPage />} />
            <Route path="/transactions/:transactionId" element={<TransactionPage />} />
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/transactions" replace />} />
      </Routes>
    </AuthProvider>
  )
}
