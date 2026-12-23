/** Format a decimal string from the API. It stays a string, so no precision is lost. */
export function formatMoney(amount, currency) {
  if (amount === null) return 'Not set'
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency }).format(amount)
}

export function formatDate(timestamp) {
  return new Date(timestamp).toLocaleDateString('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  })
}

export function formatFileSize(bytes) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

export const TRANSACTION_TYPES = {
  goods_supply: 'Goods supply',
  service_delivery: 'Service delivery',
  other: 'Other',
}

export const DOCUMENT_CATEGORIES = {
  purchase_order: 'Purchase order',
  invoice: 'Invoice',
  delivery_challan: 'Delivery challan',
  contract: 'Contract',
  acceptance_record: 'Acceptance record',
  payment_proof: 'Payment proof',
  other: 'Other',
}
