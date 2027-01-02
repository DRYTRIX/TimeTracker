# Payment Tracking Feature

## Overview

The Payment Tracking feature provides comprehensive payment management capabilities for invoices in the TimeTracker application. It allows users to record, track, and manage payments received against invoices, including support for partial payments, multiple payment methods, payment gateways, and detailed payment history.

## Features

### Core Functionality

- **Payment Recording**: Record payments against invoices with detailed information
- **Multiple Payment Methods**: Support for various payment methods (bank transfer, cash, check, credit card, PayPal, Stripe, etc.)
- **Payment Status Tracking**: Track payment status (completed, pending, failed, refunded)
- **Partial Payments**: Support for multiple partial payments against a single invoice
- **Payment Gateway Integration**: Track gateway transaction IDs and processing fees
- **Payment History**: View complete payment history for each invoice
- **Filtering and Search**: Filter payments by status, method, date range, and invoice
- **Payment Statistics**: View payment statistics and analytics

### Payment Model Fields

The Payment model includes the following fields:

| Field | Type | Description |
|-------|------|-------------|
| id | Integer | Primary key |
| invoice_id | Integer | Foreign key to invoice |
| amount | Decimal(10,2) | Payment amount |
| currency | String(3) | Currency code (e.g., EUR, USD) |
| payment_date | Date | Date payment was received |
| method | String(50) | Payment method |
| reference | String(100) | Transaction reference or check number |
| notes | Text | Additional payment notes |
| status | String(20) | Payment status (completed, pending, failed, refunded) |
| received_by | Integer | User who recorded the payment |
| gateway_transaction_id | String(255) | Payment gateway transaction ID |
| gateway_fee | Decimal(10,2) | Gateway processing fee |
| net_amount | Decimal(10,2) | Net amount after fees |
| created_at | DateTime | Payment record creation timestamp |
| updated_at | DateTime | Last update timestamp |

## Usage

### Recording a Payment

1. Navigate to **Payments** → **Record Payment** or click **Record Payment** on an invoice
2. Select the invoice (if not pre-selected)
3. Enter payment details:
   - **Amount**: Payment amount received
   - **Currency**: Always the currency of the invoice, see [Payments in another currency](#payments-in-another-currency)
   - **Payment Date**: Date payment was received
   - **Payment Method**: Select from available methods
   - **Status**: Payment status (default: completed)
   - **Reference**: Transaction ID, check number, etc.
   - **Gateway Transaction ID**: For payment gateway transactions
   - **Gateway Fee**: Processing fee charged by gateway
   - **Notes**: Additional information
4. Click **Record Payment**

### Payments in another currency

Amounts are never converted, so a payment counts only in the currency of its invoice. The form, the API (**409** `currency_mismatch`) and bulk status changes refuse a payment in another currency. Enter the amount in the invoice currency and put the original amount in the notes.

- Money that a payment provider has already taken in another currency is kept as a **pending** payment. To count it, edit the payment: enter its amount and currency as on the invoice and set it to completed. Refund such a payment in your account at the provider.
- Payments in another currency recorded by earlier versions stay as they are. You can change their notes, refund them, or enter their amount in the invoice currency.

### Viewing Payments

#### Payment List View

Navigate to **Payments** to see all payments. The list view includes:

- Summary cards showing:
  - Total number of payments
  - Total payment amount
  - Completed payments count and amount
  - Total gateway fees
  - With payments in several currencies, one amount per currency (never added together)
- Filterable table with:
  - Payment ID
  - Invoice number (clickable)
  - Amount and currency
  - Payment date
  - Payment method
  - Status badge
  - Actions (View, Edit)

#### Individual Payment View

Click on a payment to view detailed information including:

- Payment amount and status
- Payment date and method
- Reference and transaction IDs
- Gateway fee and net amount
- Received by information
- Related invoice details
- Creation and update timestamps
- Notes

### Editing a Payment

1. Navigate to the payment detail view
2. Click **Edit Payment**
3. Update the desired fields
4. Click **Update Payment**

**Note**: Editing a payment will automatically update the invoice's payment status and outstanding amount.

### Deleting a Payment

1. Navigate to the payment detail view
2. Click **Delete Payment**
3. Confirm the deletion

**Note**: Deleting a payment will automatically adjust the invoice's payment status and outstanding amount.

### Matching Bank Statements

Admins can upload a CAMT.053 or CSV statement under **Payments → Bank reconciliation**. For each line, the queue suggests open invoices with the same amount.

- Only money received is matched to invoices. Money out, such as a supplier payment, a refund or a customer's payment going back, is listed as **Money out** and can be ignored. To record a refund, use **Refund Payment** on the original payment.
- Bank line and invoice must have the same currency. Lines from a file that names no currency get the currency from Settings.
- In a CSV file, money out needs a minus sign in the amount column. A separate debit/credit column is not read.

A CSV file needs a heading line with at least `date` and `amount`. The columns may be separated by commas, semicolons or tabs.

- **Dates:** `2026-03-14`, `20260314`, `14.03.2026`, `14/03/2026` or `03/14/2026`. Whether day or month comes first is decided once for the whole file: `03/14/2026` anywhere in it makes `03/04/2026` the 4th of March. If nothing settles it, the day is read first and the page says so.
- **Amounts:** `1,250.00`, `1.250,00`, `1 250,00` and `1'250.00` are the same amount. `(50.00)` and `50.00-` are money out.
- **Three digits after the only comma or point** are read by the other amounts in the file: next to `20.50`, `1,500` is one thousand five hundred. If they do not settle it, `1,500` is 1500.00, or 1.50 in a currency with three decimals such as KWD, and `1.500` is 1.50. The page then names the line and the amount that was read.
- **Currency sign:** `€500.00` or `500.00 EUR` is read if it fits the currency column or, without one, the currency from Settings. `$500.00` in a EUR file is left out.
- Lines whose date or amount cannot be read are not imported. The page gives their number and their line numbers in the file.

### Filtering Payments

Use the filters on the payment list page to narrow down results:

- **Status**: Filter by payment status
- **Payment Method**: Filter by payment method
- **Date Range**: Filter by payment date range (from/to)
- **Invoice**: View payments for a specific invoice

### Invoice Integration

#### Payment History on Invoice

Each invoice view now includes a Payment History section showing:

- List of all payments made against the invoice
- Payment date, amount, method, reference, and status
- Total amount paid
- Outstanding amount
- Quick link to add new payment

#### Payment Status on Invoice

Invoices display:

- **Total Amount**: Invoice total
- **Amount Paid**: Sum of completed payments
- **Outstanding Amount**: Remaining balance
- **Payment Status**: Badge showing payment status (unpaid, partially paid, fully paid)

## Payment Methods

Supported payment methods include:

- Bank Transfer
- Cash
- Check
- Credit Card
- Debit Card
- PayPal (hosted checkout + refunds)
- Stripe (hosted checkout + refunds)
- Mollie (hosted checkout + refunds)
- Nano / XNO (pay page with QR, confirmed from the Nano ledger; see below)
- Wire Transfer
- Other

### Nano (XNO) gateway

Nano is a feeless cryptocurrency whose transfers settle in about a second. The Nano gateway
has no hosted checkout and no webhook, and it never holds a key:

1. Configure it under **Payment Gateways → Configure** with the Nano account that receives
   payments (`nano_...`; the checksum is verified), optionally your own node's RPC URL
   (default: a public node) and how long a quote stays valid (default 30 minutes).
2. At checkout the invoice amount is quoted in XNO: XNO invoices as they are, EUR and USD
   invoices at Kraken's last trade price. Other currencies are refused. The quote is rounded
   up to whole micro-XNO and made unique among open quotes (at most 0.000999 XNO more), so
   the amount alone identifies the invoice.
3. The customer gets a pay page (`/pay/nano/<token>`, no login needed; the token is the
   access check) with the amount, the account, a `nano:` link and a QR code that wallets fill
   in from. The page polls; a scheduled job (`check_nano_payments`, every 2 minutes) also
   settles quotes whose page was closed.
4. A payment counts when the node reports a confirmed send of exactly the quoted amount to
   the account, seen after the quote was made. It is recorded once, under its send block
   hash, as a Payment in the invoice currency. Payments arriving up to 7 days after a quote
   expired are still matched.

The gateway reads the ledger only; refunds are sent from your own wallet. Only one gateway is
active at a time, as for the other providers.

## Payment Statuses

### Completed
Payment has been successfully received and processed.

### Pending
Payment is awaiting confirmation or processing.

### Failed
Payment attempt failed or was declined.

### Refunded
Payment was refunded to the customer. Stripe, Mollie, and PayPal checkout flows support gateway refunds that update payment status and invoice amounts paid; the `payment.refunded` webhook is emitted when a refund completes.

## API Endpoints

### List Payments
```
GET /payments
```
Query parameters:
- `status`: Filter by status
- `method`: Filter by payment method
- `date_from`: Filter by start date
- `date_to`: Filter by end date
- `invoice_id`: Filter by invoice

### View Payment
```
GET /payments/<payment_id>
```

### Create Payment
```
GET /payments/create
POST /payments/create
```

Form data:
- `invoice_id` (required)
- `amount` (required)
- `currency`
- `payment_date` (required)
- `method`
- `reference`
- `status`
- `gateway_transaction_id`
- `gateway_fee`
- `notes`

### Edit Payment
```
GET /payments/<payment_id>/edit
POST /payments/<payment_id>/edit
```

### Delete Payment
```
POST /payments/<payment_id>/delete
```

### Payment Statistics
```
GET /api/payments/stats
```
Query parameters:
- `date_from`: Start date for statistics
- `date_to`: End date for statistics

Returns JSON with:
- Total payments count and amount
- Total fees and net amount
- Breakdown by payment method
- Breakdown by status
- Monthly statistics

## Database Schema

### Payments Table

```sql
CREATE TABLE payments (
    id INTEGER PRIMARY KEY,
    invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    amount NUMERIC(10, 2) NOT NULL,
    currency VARCHAR(3),
    payment_date DATE NOT NULL,
    method VARCHAR(50),
    reference VARCHAR(100),
    notes TEXT,
    status VARCHAR(20) NOT NULL DEFAULT 'completed',
    received_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    gateway_transaction_id VARCHAR(255),
    gateway_fee NUMERIC(10, 2),
    net_amount NUMERIC(10, 2),
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL
);

CREATE INDEX ix_payments_invoice_id ON payments(invoice_id);
CREATE INDEX ix_payments_payment_date ON payments(payment_date);
CREATE INDEX ix_payments_status ON payments(status);
CREATE INDEX ix_payments_received_by ON payments(received_by);
```

## Migration

The payment tracking feature includes an Alembic migration (`035_enhance_payments_table.py`) that:

1. Creates the payments table if it doesn't exist
2. Adds enhanced tracking fields (status, received_by, gateway fields)
3. Creates necessary indexes for performance
4. Sets up foreign key relationships

To apply the migration:

```bash
# Using Alembic
alembic upgrade head

# Or using Flask-Migrate
flask db upgrade
```

## Best Practices

### Recording Payments

1. **Record payments promptly**: Keep payment records up-to-date
2. **Use reference numbers**: Always include transaction IDs or check numbers
3. **Document gateway fees**: Record processing fees for accurate accounting
4. **Add notes**: Include any relevant context or special circumstances
5. **Verify amounts**: Double-check payment amounts match actual receipts

### Payment Status Management

1. **Pending payments**: Use for payments awaiting clearance
2. **Failed payments**: Record failed attempts for tracking
3. **Refunds**: Prefer the gateway refund action (Stripe/Mollie/PayPal) so status and invoice balances stay consistent; for manual refunds, set status to refunded
4. **Partial payments**: Record each payment separately for clear audit trail

### Security and Permissions

1. Regular users can only manage payments for their own invoices
2. Admins can manage all payments
3. Payment deletion adjusts invoice status automatically
4. All payment actions are logged with user information

## Troubleshooting

### Payment Not Updating Invoice Status

- Ensure payment status is set to "completed"
- Verify invoice ID is correct
- Check that payment amount is valid
- Refresh the invoice page to see updates

### Gateway Fee Not Calculating

- Ensure gateway fee field is populated
- Payment model automatically calculates net amount
- Call `calculate_net_amount()` method if needed

### Missing Payment Methods

- Payment methods can be customized in the route handler
- Add new methods to the dropdown in create/edit templates
- Methods are stored as strings in the database

## Testing

The payment tracking feature includes comprehensive tests:

### Unit Tests (`tests/test_payment_model.py`)
- Payment model creation and validation
- Net amount calculation
- Payment-invoice relationships
- Payment-user relationships
- Multiple payments per invoice
- Status handling

### Route Tests (`tests/test_payment_routes.py`)
- All CRUD operations
- Access control and permissions
- Filtering and searching
- Invalid input handling
- Payment statistics API

### Smoke Tests (`tests/test_payment_smoke.py`)
- Basic functionality verification
- Template existence
- Database schema
- End-to-end workflow
- Integration with invoices

Run tests with:

```bash
# All payment tests
pytest tests/test_payment*.py

# Specific test file
pytest tests/test_payment_model.py -v

# Smoke tests only
pytest tests/test_payment_smoke.py -v
```

## Overdue invoices vs payment reminders

Past-due **invoice status and notifications** (daily job → mark `overdue`, staff email, client portal ping) are implemented. That is **not** multi-step dunning or payment-collection reminders. Details: [Invoice reminders and recurring](features/INVOICE_REMINDERS_AND_RECURRING.md).

**Recurring invoices** (generate draft invoices on a schedule) are separate from **recurring payments** (automatic charge processing), which is not implemented here.

## Future Enhancements

Potential improvements for future versions:

1. **Multi-step payment reminders / dunning**: Offset-based schedules (`InvoiceReminderSchedule` exists unused)
2. **Payment Plans**: Support for installment payment schedules
3. **Recurring Payments**: Automatic payment processing for recurring invoices
4. **Payment Export**: Export payment history to CSV/Excel
5. **Payment Reconciliation**: Bank statement matching and reconciliation
6. **Multi-Currency**: Enhanced multi-currency support with exchange rates
7. **Payment Gateway Integration**: Direct integration with payment processors
8. **Payment Notifications**: Email notifications for payment receipt
9. **Payment Reports**: Advanced reporting and analytics
10. **Bulk Payment Import**: Import payments from CSV/Excel

## Related Features

- **Invoices**: Core invoicing functionality
- **Overdue & recurring**: [Invoice reminders and recurring](features/INVOICE_REMINDERS_AND_RECURRING.md)
- **Clients**: Client management and billing
- **Reports**: Financial reporting including payment analytics
- **Analytics**: Payment trends and statistics

## Support

For issues or questions about payment tracking:

1. Check this documentation
2. Review the test files for usage examples
3. Check the application logs for error messages
4. Consult the TimeTracker documentation

## Changelog

### Version 1.0 (2025-10-27)

Initial release of Payment Tracking feature:

- Complete payment CRUD operations
- Multiple payment methods support
- Payment status tracking
- Gateway integration support
- Payment filtering and search
- Invoice integration
- Comprehensive test coverage
- Full documentation
