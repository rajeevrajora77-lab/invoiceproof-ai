import { Outlet } from 'react-router'

import { useAuth } from '../../context/AuthContext'

export default function AppShell() {
  const { session, logout } = useAuth()
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3">
          <div className="min-w-0">
            <p className="font-semibold text-teal-800">InvoiceProof AI</p>
            <p className="truncate text-sm text-slate-600">{session.organisation.name}</p>
          </div>
          <button
            onClick={logout}
            className="shrink-0 rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-100"
          >
            Sign out
          </button>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">
        <Outlet />
      </main>
    </div>
  )
}
