import { Navigate, Outlet } from 'react-router'

import { useAuth } from '../context/AuthContext'

export function ProtectedRoute() {
  return useAuth().session ? <Outlet /> : <Navigate to="/login" replace />
}

export function PublicOnlyRoute() {
  return useAuth().session ? <Navigate to="/transactions" replace /> : <Outlet />
}
