import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import App from './App'

const BUYER = { id: 'b1', name: 'ABC Industries' }
const TRANSACTION = {
  id: 't1',
  invoice_reference: 'INV-104',
  transaction_type: 'goods_supply',
  currency: 'INR',
  expected_amount: '240000.00',
  status: 'draft',
  notes: null,
  buyer: BUYER,
}
const DOCUMENT = {
  id: 'd1',
  original_filename: 'po.pdf',
  mime_type: 'application/pdf',
  file_size_bytes: 2048,
  category: 'other',
  page_count: 2,
  duplicate_detected: false,
  uploaded_at: '2026-12-20T09:00:00Z',
}

let routes

// Answers by method and path, because some screens send two requests at once.
beforeEach(() => {
  sessionStorage.setItem(
    'invoiceproof.session',
    JSON.stringify({ token: 'token-1', organisation: { name: 'Acme' } }),
  )
  routes = {
    'GET /transactions/t1': [200, TRANSACTION],
    'GET /transactions/t1/documents': [200, []],
  }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url, { method }) => {
      const [status, body] = routes[`${method} ${url.split('/api/v1')[1].split('?')[0]}`]
      return new Response(JSON.stringify(body), { status })
    }),
  )
})
afterEach(() => {
  cleanup()
  sessionStorage.clear()
  vi.unstubAllGlobals()
})

function open(path) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

function sent(method) {
  return fetch.mock.calls.filter(([, options]) => options.method === method)
}

function type(label, value) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
}

function chooseFiles(...files) {
  fireEvent.change(screen.getByLabelText('Files'), { target: { files } })
  fireEvent.submit(screen.getByRole('button', { name: 'Upload' }).closest('form'))
}

test('a new buyer is saved once, even when the transaction needs a second try', async () => {
  routes['GET /buyers'] = [200, { items: [] }]
  routes['POST /buyers'] = [201, BUYER]
  routes['POST /transactions'] = [422, { error: { message: 'Some fields are invalid.' } }]
  open('/transactions/new')
  await screen.findByLabelText('Buyer name')
  type('Buyer name', 'ABC Industries')
  type('Expected amount in ₹ (optional)', '2,40,000.00')
  fireEvent.click(screen.getByRole('button', { name: 'Create transaction' }))
  await screen.findByRole('alert')

  routes['POST /transactions'] = [201, TRANSACTION]
  fireEvent.click(screen.getByRole('button', { name: 'Create transaction' }))
  expect(await screen.findByRole('heading', { name: 'INV-104' })).toBeTruthy()

  const posts = sent('POST')
  expect(posts.map(([url]) => url.split('/').pop())).toEqual([
    'buyers',
    'transactions',
    'transactions',
  ])
  expect(JSON.parse(posts[2][1].body)).toMatchObject({
    buyer_id: 'b1',
    expected_amount: '240000.00',
    invoice_reference: null,
  })
})

test('uploads each file and explains the ones that failed', async () => {
  open('/transactions/t1')
  await screen.findByText('No documents yet.')
  const large = new File(['x'], 'large.pdf')
  Object.defineProperty(large, 'size', { value: 11 * 1024 * 1024 })
  routes['POST /transactions/t1/documents'] = [201, DOCUMENT]
  routes['GET /transactions/t1/documents'] = [200, [DOCUMENT]]
  type('Category', 'purchase_order')
  chooseFiles(large, new File(['%PDF-'], 'po.pdf'))

  expect(await screen.findByText('po.pdf')).toBeTruthy()
  expect(screen.getByRole('alert').textContent).toContain('large.pdf: The file is larger than 10 MB.')
  const [[, options], ...others] = sent('POST')
  expect(others).toHaveLength(0)
  expect(options.body.get('category')).toBe('purchase_order')
  expect(options.body.get('file').name).toBe('po.pdf')
  expect(options.headers['Content-Type']).toBeUndefined()
})

test('changing a category saves it', async () => {
  routes['GET /transactions/t1/documents'] = [200, [{ ...DOCUMENT, duplicate_detected: true }]]
  routes['PATCH /documents/d1/classification'] = [200, { ...DOCUMENT, category: 'invoice' }]
  open('/transactions/t1')
  const select = await screen.findByLabelText('Category of po.pdf')
  expect(screen.getByText(/Possible duplicate/)).toBeTruthy()
  fireEvent.change(select, { target: { value: 'invoice' } })
  await waitFor(() => expect(select.value).toBe('invoice'))
  expect(JSON.parse(sent('PATCH')[0][1].body)).toEqual({ category: 'invoice' })
})

test('an archived transaction is read-only', async () => {
  routes['GET /transactions/t1'] = [200, { ...TRANSACTION, status: 'archived' }]
  routes['GET /transactions/t1/documents'] = [200, [DOCUMENT]]
  open('/transactions/t1')
  expect((await screen.findByLabelText('Category of po.pdf')).disabled).toBe(true)
  expect(screen.queryByRole('button', { name: 'Upload' })).toBeNull()
  expect(screen.getByRole('button', { name: 'Download' })).toBeTruthy()
})
