import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router'

import ErrorBanner from '../components/common/ErrorBanner'
import Field from '../components/common/Field'
import { PRIMARY_BUTTON } from '../components/common/styles'
import { useAuth } from '../context/AuthContext'
import { toDecimalText, TRANSACTION_TYPES } from '../format'

const NEW_BUYER = 'new'

export default function NewTransactionPage() {
  const { request } = useAuth()
  const navigate = useNavigate()
  const [buyers, setBuyers] = useState(null)
  const [buyerId, setBuyerId] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    request('/buyers?limit=100', { signal: controller.signal })
      .then(({ items }) => {
        setBuyers(items)
        if (items.length === 0) setBuyerId(NEW_BUYER)
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(failure)
      })
    return () => controller.abort()
  }, [request])

  async function createBuyer(form) {
    const buyer = await request('/buyers', {
      method: 'POST',
      body: { name: form.get('buyer_name'), gstin: form.get('gstin').trim() || null },
    })
    // Select the saved buyer, so trying again after a later error does not add it twice.
    setBuyers((current) => [...current, buyer])
    setBuyerId(buyer.id)
    return buyer.id
  }

  async function handleSubmit(event) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    setError(null)
    setBusy(true)
    try {
      const transaction = await request('/transactions', {
        method: 'POST',
        body: {
          buyer_id: buyerId === NEW_BUYER ? await createBuyer(form) : buyerId,
          invoice_reference: form.get('invoice_reference').trim() || null,
          transaction_type: form.get('transaction_type'),
          expected_amount: toDecimalText(form.get('expected_amount')) || null,
          notes: form.get('notes').trim() || null,
        },
      })
      navigate(`/transactions/${transaction.id}`)
    } catch (failure) {
      setError(failure)
      setBusy(false)
    }
  }

  const buyerOptions = {
    '': 'Select a buyer',
    ...Object.fromEntries((buyers ?? []).map((buyer) => [buyer.id, buyer.name])),
    [NEW_BUYER]: 'Add a new buyer',
  }

  return (
    <div className="max-w-lg">
      <Link to="/transactions" className="text-sm text-teal-800 underline">
        All transactions
      </Link>
      <h1 className="mt-2 mb-4 text-2xl font-semibold">New transaction</h1>
      <ErrorBanner error={error} />
      {!buyers && !error && <p role="status">Loading buyers…</p>}
      {buyers && (
        <form onSubmit={handleSubmit} className="mt-4 space-y-4">
          <Field
            label="Buyer"
            name="buyer_id"
            required
            options={buyerOptions}
            value={buyerId}
            onChange={(event) => setBuyerId(event.target.value)}
          />
          {buyerId === NEW_BUYER && (
            <div className="space-y-4 border-l-2 border-slate-300 pl-4">
              <Field label="Buyer name" name="buyer_name" required maxLength={200} />
              <Field label="GSTIN (optional)" name="gstin" hint="For example 27AABCA1234F1Z5" />
            </div>
          )}
          <Field
            label="Invoice reference (optional)"
            name="invoice_reference"
            maxLength={100}
            placeholder="INV-104"
          />
          <Field label="Type" name="transaction_type" options={TRANSACTION_TYPES} />
          <Field
            label="Expected amount in ₹ (optional)"
            name="expected_amount"
            inputMode="decimal"
            placeholder="240000.00"
          />
          <Field label="Notes (optional)" name="notes" maxLength={2000} />
          <button disabled={busy} className={PRIMARY_BUTTON}>
            {busy ? 'Creating…' : 'Create transaction'}
          </button>
        </form>
      )}
    </div>
  )
}
