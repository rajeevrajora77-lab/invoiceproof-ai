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

export function formatDateTime(timestamp) {
  return new Date(timestamp).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })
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

/** The categories that can be extracted, with the label of their own date. */
export const EXTRACTABLE_CATEGORIES = {
  purchase_order: 'PO date',
  invoice: 'Invoice date',
  delivery_challan: 'Challan date',
  payment_proof: 'Payment date',
}

export const OUTCOMES = {
  matching: 'Matching',
  missing: 'Missing',
  conflicting: 'Conflicting',
  duplicate: 'Duplicate',
  uncertain: 'Uncertain',
}

// In the order they are shown. Line items have their own table.
export const EXTRACTED_FIELDS = {
  challan_number: 'Challan number',
  invoice_number: 'Invoice number',
  po_number: 'PO number',
  document_date: 'Document date',
  delivery_date: 'Delivery date',
  due_date: 'Due date',
  amount_paid: 'Amount paid',
  payment_method: 'Payment method',
  reference_number: 'UTR or reference number',
  seller_name: 'Seller name',
  seller_gstin: 'Seller GSTIN',
  buyer_name: 'Buyer name',
  buyer_gstin: 'Buyer GSTIN',
  taxable_value: 'Taxable amount',
  cgst_amount: 'CGST',
  sgst_amount: 'SGST or UTGST',
  igst_amount: 'IGST',
  tax_amount: 'Tax amount',
  total_amount: 'Total amount',
}

export const REVIEW_REASONS = {
  not_found: 'Not found in the document',
  not_in_document: 'The AI gave a value that is not printed, so it was dropped',
  unreadable: 'Printed in a form that could not be read',
  low_confidence: 'Low confidence',
  invalid_gstin: 'Not a valid GSTIN format',
  total_mismatch: 'Taxable amount plus tax does not equal the total',
  tax_mismatch: 'CGST, SGST and IGST do not add up to the tax amount',
  row_mismatch: 'Quantity × rate does not equal the amount in some rows',
  incomplete_rows: 'Some rows have missing values',
  line_total_mismatch:
    'The rows do not add up to the taxable amount. A row may be missing, repeated or misread',
  missing_rows: 'The document numbers more rows than were extracted',
  duplicate_rows: 'The same row was extracted more often than it is printed',
  date_order: 'The due date is before the invoice date',
  party_swap: 'This looks like the other party. Seller and buyer may be swapped',
  same_party: 'Seller and buyer are the same',
  other_document_number: 'This looks like the number of another document',
  other_date: 'Printed next to a different label, such as due, PO or delivery date',
  negative_sign: 'Printed with a minus sign, brackets or Cr. Check whether it is negative',
  percentage: 'This looks like a tax rate, not an amount',
  several_references: 'More than one reference number is printed. Check which one is right',
}

/** Turn a typed amount such as "₹ 2,36,000.50" into the decimal string the API expects. */
export function toDecimalText(text) {
  return text
    .trim()
    .replace(/^(₹|rs\.?|inr)\s*/i, '')
    .replace(/[\s,]/g, '')
}

export const REVIEWED_STATUSES = ['confirmed', 'corrected']
