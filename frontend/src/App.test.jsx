import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import App from './App'
import { formatMoney } from './format'

const SESSION = {
  access_token: 'token-1',
  user: { full_name: 'Aarav Sharma' },
  organisation: { name: 'Acme Components' },
}
const TRANSACTION = {
  id: '1',
  invoice_reference: 'INV-104',
  transaction_type: 'goods_supply',
  currency: 'INR',
  expected_amount: '240000.00',
  status: 'discrepancies_open',
  document_count: 3,
  open_discrepancies: 2,
  created_at: '2026-12-20T09:00:00Z',
}

function reply(status, body) {
  fetch.mockResolvedValueOnce(new Response(JSON.stringify(body), { status }))
}

function open(path) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

function signIn() {
  fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@example.com' } })
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'secret-pass-1' } })
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
}

function storeSession() {
  const { access_token: token, ...rest } = SESSION
  sessionStorage.setItem('invoiceproof.session', JSON.stringify({ token, ...rest }))
}

beforeEach(() => vi.stubGlobal('fetch', vi.fn()))
afterEach(() => {
  cleanup()
  sessionStorage.clear()
  vi.unstubAllGlobals()
})

test('signed-out visitors are sent to sign in, then see their transactions', async () => {
  open('/transactions')
  reply(200, SESSION)
  reply(200, { items: [TRANSACTION], page: 1, limit: 20, total: 1 })
  signIn()

  expect(await screen.findByText('INV-104')).toBeTruthy()
  expect(screen.getByText('Acme Components')).toBeTruthy()
  expect(screen.getByText('₹2,40,000.00')).toBeTruthy()
  expect(screen.getByText('Discrepancies open')).toBeTruthy()
  expect(fetch.mock.lastCall[1].headers.Authorization).toBe('Bearer token-1')
})

test('a failed sign-in shows the server message', async () => {
  open('/login')
  reply(401, { error: { code: 'INVALID_CREDENTIALS', message: 'Invalid email or password.' } })
  signIn()
  expect((await screen.findByRole('alert')).textContent).toBe('Invalid email or password.')
})

test('an expired session returns to sign in and is cleared', async () => {
  storeSession()
  reply(401, { error: { code: 'TOKEN_INVALID_OR_EXPIRED', message: 'Expired' } })
  open('/transactions')
  expect(await screen.findByText('Your session has expired. Sign in again.')).toBeTruthy()
  expect(sessionStorage.getItem('invoiceproof.session')).toBeNull()
})

test('an unreachable server is explained', async () => {
  storeSession()
  fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'))
  open('/transactions')
  expect((await screen.findByRole('alert')).textContent).toContain('Cannot reach the server')
})

test('next loads the second page', async () => {
  storeSession()
  reply(200, { items: [TRANSACTION], page: 1, limit: 20, total: 21 })
  open('/transactions')
  reply(200, {
    items: [{ ...TRANSACTION, id: '2', invoice_reference: 'INV-084' }],
    page: 2,
    limit: 20,
    total: 21,
  })
  fireEvent.click(await screen.findByRole('button', { name: 'Next' }))
  expect(await screen.findByText('INV-084')).toBeTruthy()
  expect(fetch.mock.lastCall[0]).toContain('page=2')
})

test('sign out ends the session', async () => {
  storeSession()
  reply(200, { items: [], page: 1, limit: 20, total: 0 })
  open('/transactions')
  expect(await screen.findByText('No transactions yet.')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))
  expect(screen.getByRole('heading', { name: 'Sign in' })).toBeTruthy()
  expect(sessionStorage.getItem('invoiceproof.session')).toBeNull()
})

test('large amounts keep every digit', () => {
  expect(formatMoney('9999999999999.99', 'INR')).toBe('₹99,99,99,99,99,999.99')
  expect(formatMoney(null, 'INR')).toBe('Not set')
})
