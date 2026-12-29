import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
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
  processing_status: 'uploaded',
  processing_error: null,
  processed_at: null,
  page_count: 2,
  duplicate_detected: false,
  uploaded_at: '2026-12-20T09:00:00Z',
}

const NO_RUN = { matched_at: null, is_stale: false, counts: {}, checks: [] }
const CHECKLIST = {
  items: [
    { category: 'purchase_order', required: true, state: 'missing' },
    { category: 'payment_proof', required: false, state: 'missing' },
  ],
  disclaimer: 'Not legal advice.',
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
    'GET /transactions/t1/validation-summary': [200, NO_RUN],
    'GET /transactions/t1/discrepancies': [200, { items: [] }],
    'GET /transactions/t1/checklist': [200, CHECKLIST],
    'GET /transactions/t1/timeline': [200, { transaction_id: 't1', events: [], undated_events: [] }],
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
  type('Expected amount in ₹ (optional)', '₹ 2,40,000.00')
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
  routes['GET /transactions/t1/documents'] = [200, [{ ...DOCUMENT, category: 'invoice' }]]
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

const INVOICE = { ...DOCUMENT, original_filename: 'invoice.pdf', category: 'invoice' }

function field(name, value, extra) {
  return {
    id: name,
    field_name: name,
    effective_value: value,
    value_type: 'string',
    source_text: null,
    page_number: 1,
    extraction_method: 'llm_structured',
    confidence_score: 0.96,
    review_status: 'unverified',
    review_reasons: [],
    ...extra,
  }
}

test('extracting an invoice shows its progress and then its fields', async () => {
  routes['GET /transactions/t1/documents'] = [200, [INVOICE]]
  routes['POST /documents/d1/extract'] = [202, { processing_status: 'processing' }]
  routes['GET /documents/d1/extracted-fields'] = [
    200,
    {
      items: [
        field('invoice_number', 'SF/2026/104'),
        field('total_amount', '236000.00', { value_type: 'decimal', source_text: 'Rs. 2,36,000' }),
        field('igst_amount', null, { value_type: 'decimal', confidence_score: null }),
        field('due_date', null, {
          page_number: null,
          confidence_score: null,
          review_status: 'needs_review',
          review_reasons: ['not_found'],
        }),
        field('line_items', [
          {
            description: 'Steel bolts',
            quantity: '1000',
            rate: null,
            amount: '120000.00',
            page_number: 1,
          },
        ]),
      ],
    },
  ]
  open('/transactions/t1')
  const button = await screen.findByRole('button', { name: 'Extract fields' })

  routes['GET /transactions/t1/documents'] = [
    200,
    [{ ...INVOICE, processing_status: 'processing' }],
  ]
  fireEvent.click(button)
  expect(await screen.findByText('Extracting…')).toBeTruthy()
  expect(JSON.parse(sent('POST')[0][1].body)).toEqual({ force_reextract: false })
  expect(screen.queryByRole('button', { name: 'Extract fields' })).toBeNull()

  // The page asks again by itself.
  routes['GET /transactions/t1/documents'] = [
    200,
    [{ ...INVOICE, processing_status: 'needs_review', processed_at: '2026-12-24T09:00:00Z' }],
  ]
  fireEvent.click(await screen.findByRole('button', { name: 'View fields' }, { timeout: 4000 }))
  expect(await screen.findByText('SF/2026/104')).toBeTruthy()
  const row = (name) => screen.getByRole('rowheader', { name }).closest('tr').textContent
  expect(row('Total amount')).toContain('2,36,000.00')
  expect(row('Total amount')).toContain('96%')
  expect(row('Due date')).toContain('Not found')
  expect(row('Due date')).toContain('Needs review')
  expect(screen.queryByRole('rowheader', { name: 'IGST' })).toBeNull()
  expect(screen.getByText('Steel bolts').closest('tr').textContent).toContain('Not found')
})

test('a failed extraction explains itself and can be tried again', async () => {
  routes['GET /transactions/t1/documents'] = [
    200,
    [
      {
        ...INVOICE,
        processing_status: 'extraction_deferred',
        processing_error: 'The AI service did not respond. Try again.',
      },
    ],
  ]
  routes['POST /documents/d1/extract'] = [503, { error: { message: 'AI extraction is not set up.' } }]
  open('/transactions/t1')
  expect(await screen.findByText('The AI service did not respond. Try again.')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
  expect((await screen.findByRole('alert')).textContent).toContain('not set up')
})

test('a document without a known category offers no extraction', async () => {
  routes['GET /transactions/t1/documents'] = [200, [DOCUMENT]]
  open('/transactions/t1')
  await screen.findByText('po.pdf')
  expect(screen.queryByRole('button', { name: 'Extract fields' })).toBeNull()
})

test('an interrupted extraction is found by itself and can be tried again', async () => {
  routes['GET /transactions/t1/documents'] = [
    200,
    [{ ...INVOICE, processing_status: 'processing' }],
  ]
  open('/transactions/t1')
  expect(await screen.findByText('Extracting…')).toBeTruthy()

  // The server is down for a while. The page keeps asking.
  routes['GET /transactions/t1/documents'] = [500, { error: { message: 'Database is down.' } }]
  expect(await screen.findByText('Database is down.', {}, { timeout: 4000 })).toBeTruthy()

  routes['GET /transactions/t1/documents'] = [
    200,
    [
      {
        ...INVOICE,
        processing_status: 'failed',
        processing_error: 'The extraction was interrupted. Try again.',
      },
    ],
  ]
  const retry = await screen.findByRole('button', { name: 'Try again' }, { timeout: 4000 })
  expect(screen.getByText('The extraction was interrupted. Try again.')).toBeTruthy()
  expect(screen.queryByText('Database is down.')).toBeNull()

  routes['POST /documents/d1/extract'] = [202, { processing_status: 'processing' }]
  routes['GET /transactions/t1/documents'] = [
    200,
    [{ ...INVOICE, processing_status: 'completed', processed_at: '2026-12-24T09:00:00Z' }],
  ]
  fireEvent.click(retry)
  expect(await screen.findByText('Extracted')).toBeTruthy()
  expect(JSON.parse(sent('POST')[0][1].body)).toEqual({ force_reextract: false })
}, 15000)

test.each(['failed', 'ocr_failed', 'extraction_deferred'])('%s offers a retry', async (status) => {
  routes['GET /transactions/t1/documents'] = [200, [{ ...INVOICE, processing_status: status }]]
  open('/transactions/t1')
  expect(await screen.findByRole('button', { name: 'Try again' })).toBeTruthy()
})

test('a suspicious value is shown unchanged with its reason', async () => {
  const done = { processing_status: 'needs_review', processed_at: '2026-12-24T09:00:00Z' }
  routes['GET /transactions/t1/documents'] = [200, [{ ...INVOICE, ...done }]]
  routes['GET /documents/d1/extracted-fields'] = [
    200,
    {
      items: [
        field('seller_name', 'ABC Industries', {
          review_status: 'needs_review',
          review_reasons: ['party_swap'],
        }),
      ],
    },
  ]
  open('/transactions/t1')
  fireEvent.click(await screen.findByRole('button', { name: 'View fields' }))
  const row = (await screen.findByRole('rowheader', { name: 'Seller name' })).closest('tr')
  expect(row.textContent).toContain('ABC Industries')
  expect(row.textContent).toContain('Seller and buyer may be swapped')
})

test('rows that do not add up and a wrong date are explained, and a minus sign is shown', async () => {
  const done = { processing_status: 'needs_review', processed_at: '2026-12-24T09:00:00Z' }
  const row = { description: 'Returned nuts', quantity: '-2', rate: '50.00', page_number: 1 }
  routes['GET /transactions/t1/documents'] = [200, [{ ...INVOICE, ...done }]]
  routes['GET /documents/d1/extracted-fields'] = [
    200,
    {
      items: [
        field('document_date', '2026-12-09', {
          review_status: 'needs_review',
          review_reasons: ['other_date'],
        }),
        field('line_items', [{ ...row, amount: '-100.00' }], {
          value_type: 'line_items',
          review_status: 'needs_review',
          review_reasons: ['line_total_mismatch', 'missing_rows', 'duplicate_rows'],
        }),
      ],
    },
  ]
  open('/transactions/t1')
  fireEvent.click(await screen.findByRole('button', { name: 'View fields' }))
  const date = (await screen.findByRole('rowheader', { name: 'Invoice date' })).closest('tr')
  expect(date.textContent).toContain('2026-12-09')
  expect(date.textContent).toContain('Printed next to a different label')
  const items = screen.getByRole('rowheader', { name: 'Line items' }).closest('tr')
  expect(items.textContent).toContain('The rows do not add up to the taxable amount')
  expect(items.textContent).toContain('numbers more rows than were extracted')
  expect(items.textContent).toContain('more often than it is printed')
  expect(screen.getByText('-₹100.00')).toBeTruthy()
})

// --- Confirm and correct ------------------------------------------------------

const REVIEW_FIELDS = [
  field('invoice_number', 'SF/2026/104', { extraction_run_id: 'r1' }),
  field('total_amount', '236000.00', {
    value_type: 'decimal',
    source_text: 'Rs. 2,36,000.00',
    page_number: 2,
    extraction_run_id: 'r1',
  }),
  field('due_date', null, {
    value_type: 'date',
    page_number: null,
    confidence_score: null,
    review_status: 'needs_review',
    review_reasons: ['not_found'],
    extraction_run_id: 'r1',
  }),
  field(
    'line_items',
    [
      {
        description: 'Steel bolts',
        quantity: '1000',
        rate: '120',
        amount: '120000.00',
        page_number: 1,
      },
    ],
    { value_type: 'line_items', extraction_run_id: 'r1' },
  ),
]

async function openReview({ transaction = TRANSACTION, items = REVIEW_FIELDS } = {}) {
  sessionStorage.setItem(
    'invoiceproof.session',
    JSON.stringify({ token: 'token-1', user: { id: 'u1' }, organisation: { name: 'Acme' } }),
  )
  vi.stubGlobal(
    'URL',
    Object.assign(URL, { createObjectURL: () => 'blob:original', revokeObjectURL: () => {} }),
  )
  const done = { processing_status: 'needs_review', processed_at: '2026-12-24T09:00:00Z' }
  routes['GET /transactions/t1'] = [200, transaction]
  routes['GET /transactions/t1/documents'] = [200, [{ ...INVOICE, ...done }]]
  routes['GET /documents/d1/extracted-fields'] = [200, { items }]
  routes['GET /documents/d1/download'] = [200, {}]
  open('/transactions/t1')
  fireEvent.click(await screen.findByRole('button', { name: 'View fields' }))
  await screen.findByRole('rowheader', { name: 'Invoice number' })
}

const rowOf = (name) => screen.getByRole('rowheader', { name }).closest('tr')
const reviewed = { reviewed_by: 'u1', reviewed_at: '2026-12-25T06:00:00Z' }

test('the original is shown beside the fields and follows the page links', async () => {
  await openReview()
  const frame = await screen.findByTitle('invoice.pdf, page 1')
  expect(frame.getAttribute('src')).toBe('blob:original#page=1')
  expect(fetch.mock.calls.some(([url]) => url.endsWith('/download?disposition=inline'))).toBe(true)
  fireEvent.click(screen.getByRole('button', { name: 'Show page 2 of the original' }))
  expect((await screen.findByTitle('invoice.pdf, page 2')).getAttribute('src')).toBe(
    'blob:original#page=2',
  )
})

test('counts the fields that need review and can show only those', async () => {
  await openReview()
  expect(screen.getByText('1 field needs review, 0 reviewed')).toBeTruthy()
  fireEvent.click(screen.getByLabelText('Show only fields that need review'))
  expect(screen.getByRole('rowheader', { name: 'Due date' })).toBeTruthy()
  expect(screen.queryByRole('rowheader', { name: 'Invoice number' })).toBeNull()
  expect(screen.queryByRole('rowheader', { name: 'Line items' })).toBeNull()
})

test('confirming a field saves it with the run that was shown', async () => {
  routes['POST /extracted-fields/invoice_number/confirm'] = [
    200,
    { ...REVIEW_FIELDS[0], review_status: 'confirmed', ...reviewed },
  ]
  await openReview()
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Invoice number' }))
  await waitFor(() => expect(rowOf('Invoice number').textContent).toContain('Confirmed'))
  expect(rowOf('Invoice number').textContent).toContain('by you')
  expect(JSON.parse(sent('POST')[0][1].body)).toEqual({ extraction_run_id: 'r1' })
  expect(screen.getByText('1 field needs review, 1 reviewed')).toBeTruthy()
})

test('an edited amount is sent as a plain decimal and the AI value stays visible', async () => {
  routes['PATCH /extracted-fields/total_amount/correct'] = [
    200,
    {
      ...REVIEW_FIELDS[1],
      extracted_value: '236000.00',
      effective_value: '240000.50',
      review_status: 'corrected',
      ...reviewed,
    },
  ]
  await openReview()
  fireEvent.click(screen.getByRole('button', { name: 'Edit Total amount' }))
  type('New value for Total amount', '₹ 2,40,000.50')
  type('Note for Total amount (optional)', 'Misread 6 as 0')
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await waitFor(() => expect(rowOf('Total amount').textContent).toContain('Corrected'))
  expect(JSON.parse(sent('PATCH')[0][1].body)).toEqual({
    override_value: '240000.50',
    note: 'Misread 6 as 0',
    extraction_run_id: 'r1',
  })
  expect(rowOf('Total amount').textContent).toContain('2,40,000.50')
  expect(rowOf('Total amount').textContent).toContain('AI read ₹2,36,000.00')
  expect(rowOf('Total amount').textContent).toContain('Printed as Rs. 2,36,000.00')
})

test('the server explains a wrong value and nothing changes', async () => {
  routes['PATCH /extracted-fields/due_date/correct'] = [
    422,
    { error: { code: 'INVALID_VALUE', message: 'Enter a real date as YYYY-MM-DD.' } },
  ]
  await openReview()
  fireEvent.click(screen.getByRole('button', { name: 'Edit Due date' }))
  expect(screen.getByLabelText('New value for Due date').type).toBe('date')
  type('New value for Due date', '2027-01-04')
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  expect((await screen.findByRole('alert')).textContent).toContain('Enter a real date')
  expect(rowOf('Due date').textContent).toContain('Needs review')
})

test('rejecting asks for a reason first', async () => {
  routes['PATCH /extracted-fields/due_date/correct'] = [
    200,
    { ...REVIEW_FIELDS[2], review_status: 'corrected', ...reviewed },
  ]
  await openReview()
  fireEvent.click(screen.getByRole('button', { name: 'Reject Due date' }))
  fireEvent.click(screen.getByRole('button', { name: 'Reject value' }))
  expect((await screen.findByRole('alert')).textContent).toContain('Say why')
  expect(sent('PATCH')).toHaveLength(0)
  type('Reason for rejecting Due date', 'Not printed on this invoice')
  fireEvent.click(screen.getByRole('button', { name: 'Reject value' }))
  await waitFor(() => expect(rowOf('Due date').textContent).toContain('Rejected'))
  expect(JSON.parse(sent('PATCH')[0][1].body)).toEqual({
    override_value: null,
    note: 'Not printed on this invoice',
    extraction_run_id: 'r1',
  })
})

test('line items are edited, added and removed, then saved as one correction', async () => {
  routes['PATCH /extracted-fields/line_items/correct'] = [
    200,
    {
      ...REVIEW_FIELDS[3],
      effective_value: [
        {
          description: 'Steel bolts M8',
          quantity: '1000',
          rate: '120',
          amount: '1,20,000.00',
          page_number: 1,
        },
      ],
      review_status: 'corrected',
      ...reviewed,
    },
  ]
  await openReview()
  fireEvent.click(screen.getByRole('button', { name: 'Edit Line items' }))
  type('Row 1 description', 'Steel bolts M8')
  fireEvent.click(screen.getByRole('button', { name: 'Add row' }))
  type('Row 2 description', 'Washers')
  type('Row 2 quantity', '1,000')
  type('Row 2 rate', '₹ 1.50')
  type('Row 2 amount', '₹ 1,500')
  fireEvent.click(screen.getByRole('button', { name: 'Add row' }))
  fireEvent.click(screen.getByRole('button', { name: 'Remove row 3' }))
  fireEvent.click(screen.getByRole('button', { name: 'Save rows' }))
  expect(await screen.findByText('Steel bolts M8')).toBeTruthy()
  expect(JSON.parse(sent('PATCH')[0][1].body)).toEqual({
    override_value: [
      {
        description: 'Steel bolts M8',
        quantity: '1000',
        rate: '120',
        amount: '120000.00',
        page_number: 1,
      },
      { description: 'Washers', quantity: '1000', rate: '1.50', amount: '1500', page_number: null },
    ],
    note: null,
    extraction_run_id: 'r1',
  })
})

test('a value replaced by a new extraction is loaded again', async () => {
  routes['POST /extracted-fields/invoice_number/confirm'] = [
    409,
    { error: { code: 'FIELD_CHANGED', message: 'This field changed after the page was loaded.' } },
  ]
  await openReview()
  routes['GET /documents/d1/extracted-fields'] = [
    200,
    { items: [{ ...REVIEW_FIELDS[0], effective_value: 'SF/2026/105', extraction_run_id: 'r2' }] },
  ]
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Invoice number' }))
  expect(await screen.findByText('SF/2026/105')).toBeTruthy()
  expect(screen.getByRole('alert').textContent).toContain('changed after the page was loaded')
})

test('review actions are hidden when the transaction is archived', async () => {
  await openReview({ transaction: { ...TRANSACTION, status: 'archived' } })
  expect(screen.queryByRole('button', { name: 'Confirm Invoice number' })).toBeNull()
  const fields = screen.getByRole('region', { name: 'Extracted fields of invoice.pdf' })
  expect(within(fields).queryByRole('columnheader', { name: 'Actions' })).toBeNull()
  expect(screen.getByText('1 field needs review, 0 reviewed')).toBeTruthy()
})

test('a purchase order can be extracted and names its own date', async () => {
  const order = { ...DOCUMENT, category: 'purchase_order' }
  routes['GET /transactions/t1/documents'] = [200, [order]]
  open('/transactions/t1')
  expect(await screen.findByRole('button', { name: 'Extract fields' })).toBeTruthy()
  cleanup()

  const done = { processing_status: 'completed', processed_at: '2026-12-24T09:00:00Z' }
  routes['GET /transactions/t1/documents'] = [200, [{ ...order, ...done }]]
  routes['GET /documents/d1/extracted-fields'] = [
    200,
    { items: [field('po_number', 'PO-2026-045'), field('document_date', '2026-11-20')] },
  ]
  open('/transactions/t1')
  fireEvent.click(await screen.findByRole('button', { name: 'View fields' }))
  expect(await screen.findByRole('rowheader', { name: 'PO number' })).toBeTruthy()
  expect(screen.getByRole('rowheader', { name: 'PO date' })).toBeTruthy()
})

const QUANTITY = {
  id: 'x1',
  label: 'Quantity: Steel bolts',
  severity: 'high',
  status: 'open',
  version: 1,
  explanation: 'Invoice quantity (120) exceeds purchase order quantity (100) by 20.',
  compared_values: [
    { label: 'PO quantity', document_id: 'd1', value: '100', page_number: 2, kind: 'text' },
    { label: 'Invoice quantity', document_id: 'd2', value: null, page_number: null, kind: 'text' },
  ],
  found_in_last_run: true,
  resolution_note: null,
  reviewed_by: null,
  reviewed_at: null,
}
const TOTAL_CHECK = {
  key: 'total',
  label: 'Total',
  outcome: 'matching',
  explanation: 'The total is the same on both documents.',
  compared_values: [
    { label: 'PO total', document_id: 'd1', value: '118000.00', page_number: 1, kind: 'money' },
  ],
  is_reviewed: false,
  needs_decision: false,
}
const RUN = {
  matched_at: '2026-12-25T09:00:00Z',
  is_stale: false,
  summary_invoice_total: '118000.00',
  summary_total_paid: null,
  summary_balance_due: null,
  counts: { matching: 7, missing: 0, conflicting: 1, duplicate: 0, uncertain: 0 },
  checks: [{ ...TOTAL_CHECK, key: 'quantity', label: 'Hidden', needs_decision: true }, TOTAL_CHECK],
}
const EXTRACTED = {
  ...DOCUMENT,
  category: 'purchase_order',
  processing_status: 'completed',
  processed_at: '2026-12-24T09:00:00Z',
}

test('running the checks shows the problems and the values behind them', async () => {
  routes['GET /transactions/t1/documents'] = [200, [EXTRACTED]]
  routes['GET /documents/d1/extracted-fields'] = [200, { items: [] }]
  routes['POST /transactions/t1/match'] = [200, {}]
  open('/transactions/t1')
  expect(await screen.findByText('Not legal advice.')).toBeTruthy()
  expect(screen.queryByText(/Problems to decide/)).toBeNull()

  routes['GET /transactions/t1/validation-summary'] = [200, RUN]
  routes['GET /transactions/t1/discrepancies'] = [200, { items: [QUANTITY] }]
  routes['GET /transactions/t1'] = [200, { ...TRANSACTION, status: 'discrepancies_open' }]
  fireEvent.click(screen.getByRole('button', { name: 'Run checks' }))
  expect(await screen.findByText(QUANTITY.explanation)).toBeTruthy()
  expect(screen.getByText('Problems to decide (1)')).toBeTruthy()
  expect(await screen.findByText('Discrepancies open')).toBeTruthy()
  expect(screen.getByText('Conflicting').closest('div').textContent).toBe('Conflicting1')
  expect(screen.getByText('Invoice quantity').closest('div').textContent).toContain('Not found')
  // A match that nobody confirmed says so, and problems are not listed twice.
  expect(screen.getByText('Other checks (1)')).toBeTruthy()
  expect(screen.getByText(/nobody has confirmed/)).toBeTruthy()
  expect(screen.queryByText('Hidden')).toBeNull()

  fireEvent.click(screen.getByRole('button', { name: 'Show page 2 of po.pdf' }))
  expect(await screen.findByRole('region', { name: 'Original of po.pdf' })).toBeTruthy()
})

test('closing a problem needs a note', async () => {
  routes['GET /transactions/t1/documents'] = [200, [EXTRACTED]]
  routes['GET /transactions/t1/validation-summary'] = [200, { ...RUN, is_stale: true }]
  routes['GET /transactions/t1/discrepancies'] = [200, { items: [QUANTITY] }]
  open('/transactions/t1')
  fireEvent.click(await screen.findByRole('button', { name: 'Resolve: Quantity: Steel bolts' }))
  expect(screen.getByText(/Something changed after this run/)).toBeTruthy()
  const submit = () =>
    fireEvent.submit(screen.getByRole('button', { name: 'Resolve' }).closest('form'))
  submit()
  expect((await screen.findByRole('alert')).textContent).toContain('Write a note')
  expect(sent('PATCH')).toHaveLength(0)

  type('Why? Note for: Quantity: Steel bolts', ' Buyer agreed ')
  routes['PATCH /discrepancies/x1'] = [200, {}]
  routes['GET /transactions/t1/discrepancies'] = [
    200,
    {
      items: [
        {
          ...QUANTITY,
          status: 'resolved',
          resolution_note: 'Buyer agreed',
          reviewed_at: '2026-12-25T10:00:00Z',
        },
      ],
    },
  ]
  submit()
  expect(await screen.findByText('Resolved or dismissed (1)')).toBeTruthy()
  expect(screen.getByText('No open problems in the checks that were run.')).toBeTruthy()
  expect(JSON.parse(sent('PATCH')[0][1].body)).toEqual({
    status: 'resolved',
    resolution_note: 'Buyer agreed',
    version: 1,
  })
})

test('the checks of an archived transaction can only be read', async () => {
  routes['GET /transactions/t1'] = [200, { ...TRANSACTION, status: 'archived' }]
  routes['GET /transactions/t1/validation-summary'] = [200, RUN]
  routes['GET /transactions/t1/discrepancies'] = [200, { items: [QUANTITY] }]
  open('/transactions/t1')
  expect(await screen.findByText(QUANTITY.explanation)).toBeTruthy()
  expect(screen.queryByRole('button', { name: /Run checks/ })).toBeNull()
  expect(screen.queryByRole('button', { name: /Resolve/ })).toBeNull()
})

test('the payment summary shows what is paid and due, and never a guess', async () => {
  routes['GET /transactions/t1/validation-summary'] = [200, RUN]
  open('/transactions/t1')
  const read = async () => (await screen.findByLabelText('Payment summary')).textContent
  expect(await read()).toBe('Invoice total₹1,18,000.00PaidNot knownStill dueNot known')
  cleanup()

  routes['GET /transactions/t1/validation-summary'] = [
    200,
    { ...RUN, summary_total_paid: '58000.00', summary_balance_due: '60000.00' },
  ]
  open('/transactions/t1')
  expect(await read()).toBe('Invoice total₹1,18,000.00Paid₹58,000.00Still due₹60,000.00')
})

test('a payment proof can be extracted and shows its own fields', async () => {
  const done = { processing_status: 'completed', processed_at: '2026-12-24T09:00:00Z' }
  const proof = { ...DOCUMENT, category: 'payment_proof' }
  routes['GET /transactions/t1/documents'] = [200, [proof]]
  open('/transactions/t1')
  expect(await screen.findByRole('button', { name: 'Extract fields' })).toBeTruthy()
  cleanup()

  routes['GET /transactions/t1/documents'] = [200, [{ ...proof, ...done }]]
  routes['GET /documents/d1/extracted-fields'] = [
    200,
    {
      items: [
        field('document_date', '2026-12-15'),
        field('amount_paid', '58000.00', { value_type: 'decimal' }),
        field('reference_number', 'ABCDN52026121500', { confidence_score: null }),
      ],
    },
  ]
  open('/transactions/t1')
  fireEvent.click(await screen.findByRole('button', { name: 'View fields' }))
  expect(await screen.findByRole('rowheader', { name: 'Payment date' })).toBeTruthy()
  expect(rowOf('Amount paid').textContent).toContain('₹58,000.00')
  expect(rowOf('UTR or reference number').textContent).toContain('ABCDN52026121500')
  expect(screen.queryByRole('rowheader', { name: 'Line items' })).toBeNull()
})

const EXPORT = 'Export Evidence Pack (PDF)'
const PACK = { filename: 'evidence-pack-INV-104.pdf' }

test('one click creates the Evidence Pack and downloads it', async () => {
  URL.createObjectURL = vi.fn(() => 'blob:pack')
  URL.revokeObjectURL = vi.fn()
  const saved = []
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function () {
    saved.push([this.href, this.download])
  })
  routes['GET /transactions/t1'] = [200, { ...TRANSACTION, status: 'ready_for_export' }]
  routes['POST /transactions/t1/evidence-pack'] = [200, PACK]
  routes['GET /transactions/t1/evidence-pack/download'] = [200, {}]
  open('/transactions/t1')
  fireEvent.click(await screen.findByRole('button', { name: EXPORT }))
  expect(await screen.findByText('evidence-pack-INV-104.pdf was downloaded.')).toBeTruthy()
  expect(saved).toEqual([['blob:pack', 'evidence-pack-INV-104.pdf']])
  expect(screen.queryByText(/PDF will/)).toBeNull()
  click.mockRestore()
})

test('a failed export explains itself and can be tried again', async () => {
  routes['POST /transactions/t1/evidence-pack'] = [
    500,
    { error: { code: 'EXPORT_FAILED', message: 'The Evidence Pack could not be created.' } },
  ]
  open('/transactions/t1')
  fireEvent.click(await screen.findByRole('button', { name: EXPORT }))
  expect((await screen.findByRole('alert')).textContent).toContain('could not be created')
  expect(screen.getByRole('button', { name: EXPORT }).disabled).toBe(false)
  expect(sent('GET').some(([url]) => url.endsWith('/evidence-pack/download'))).toBe(false)
})

test('the export warns about an unfinished review but stays possible', async () => {
  const detail = { ...TRANSACTION, status: 'discrepancies_open', open_discrepancies: 2 }
  routes['GET /transactions/t1'] = [200, detail]
  open('/transactions/t1')
  expect(await screen.findByText('Open problems: 2. The PDF will list them.')).toBeTruthy()
  expect(screen.getByRole('button', { name: EXPORT }).disabled).toBe(false)
  cleanup()

  routes['GET /transactions/t1'] = [200, { ...TRANSACTION, status: 'in_review' }]
  routes['GET /transactions/t1/documents'] = [200, [{ ...DOCUMENT, processing_status: 'processing' }]]
  open('/transactions/t1')
  expect(await screen.findByText(/The review is not finished/)).toBeTruthy()
  expect(screen.getByRole('button', { name: EXPORT }).disabled).toBe(true)
})

test('timeline renders dated and undated events', async () => {
  routes['GET /transactions/t1/timeline'] = [
    200,
    {
      transaction_id: 't1',
      events: [
        {
          event_type: 'order',
          event_date: '2026-11-20',
          date_status: 'verified',
          number: 'PO-55',
          amount: null,
          source_document_id: 'd1',
          page_number: 1,
        },
      ],
      undated_events: [
        {
          event_type: 'delivery',
          event_date: null,
          date_status: 'missing',
          number: 'DC-88',
          amount: null,
          source_document_id: 'd2',
          page_number: null,
        },
      ],
    },
  ]
  open('/transactions/t1')
  expect(await screen.findByText('2026-11-20')).toBeTruthy()
  expect(screen.getByText('PO-55')).toBeTruthy()
  expect(screen.getByText('Verified')).toBeTruthy()
  expect(screen.getByText('Undated events')).toBeTruthy()
  expect(screen.getByText(/DC-88/)).toBeTruthy()
})

test('message draft generates editable subject and body without auto-sending', async () => {
  routes['POST /transactions/t1/copilot/draft'] = [
    200,
    {
      draft_type: 'clarification',
      subject: 'Clarification: INV-104',
      body: 'Hello ABC Industries team, please confirm quantity.',
      requires_human_approval: true,
      auto_sent: false,
      notice: 'Draft only. Review carefully before copying and sending externally.',
    },
  ]
  open('/transactions/t1')
  fireEvent.click(await screen.findByRole('button', { name: 'Generate draft' }))
  expect(await screen.findByText(/Draft only\. Review carefully/)).toBeTruthy()
  expect(screen.getByLabelText('Subject').value).toBe('Clarification: INV-104')
  expect(screen.getByLabelText('Body').value).toBe(
    'Hello ABC Industries team, please confirm quantity.',
  )
  fireEvent.click(screen.getByRole('button', { name: 'Copy message' }))
  expect(
    await screen.findByText('Could not copy automatically. Select the text and copy manually.'),
  ).toBeTruthy()
})

test('timeline refreshes after confirming a field even if transaction updated_at is unchanged', async () => {
  const timelineEvent = (dateStatus) => ({
    transaction_id: 't1',
    events: [
      {
        event_type: 'invoice',
        event_date: '2026-12-05',
        date_status: dateStatus,
        number: 'INV-104',
        amount: null,
        source_document_id: 'd1',
        page_number: 1,
      },
    ],
    undated_events: [],
  })
  routes['GET /transactions/t1/timeline'] = [200, timelineEvent('unverified')]
  routes['POST /extracted-fields/invoice_number/confirm'] = [
    200,
    { ...REVIEW_FIELDS[0], review_status: 'confirmed', ...reviewed },
  ]
  await openReview()
  const timeline = screen.getByRole('region', { name: 'Timeline' })
  expect(await within(timeline).findByText('Not reviewed')).toBeTruthy()

  routes['GET /transactions/t1/timeline'] = [200, timelineEvent('verified')]
  fireEvent.click(screen.getByRole('button', { name: 'Confirm Invoice number' }))
  expect(await within(timeline).findByText('Verified')).toBeTruthy()
})
