# Invoice Expenses Feature

## Overview

The TimeTracker application now supports adding expenses to invoices. This feature allows you to track billable expenses such as travel, meals, accommodation, and other project-related costs, and include them directly in client invoices.

## Key Features

- **Link expenses to invoices**: Associate billable expenses with specific invoices
- **Automatic total calculation**: Expenses are automatically included in invoice subtotals and tax calculations
- **Multiple expense categories**: Support for travel, meals, accommodation, supplies, software, equipment, services, marketing, training, and other categories
- **Expense tracking**: Track vendor information, receipts, dates, and detailed descriptions
- **PDF and CSV export**: Expenses are included in invoice PDF and CSV exports
- **Flexible workflow**: Add expenses during invoice creation or edit existing invoices to add/remove expenses

## How It Works

### 1. Creating Billable Expenses

Expenses must be created and marked as billable before they can be added to invoices. To create a billable expense:

1. Navigate to the Expenses section
2. Click "Add Expense"
3. Fill in the expense details:
   - **Title**: Short description (e.g., "Travel to Client Meeting")
   - **Description**: Detailed information about the expense
   - **Category**: Select from available categories (travel, meals, accommodation, etc.)
   - **Amount**: The expense amount (excluding tax)
   - **Tax Amount**: If applicable, the tax amount
   - **Date**: When the expense was incurred
   - **Vendor**: Who you paid (optional)
   - **Billable**: Check this box to make the expense available for invoicing
4. Save the expense

### 2. Adding Expenses to Invoices

Expenses are added on the **new-invoice step 1** and on the draft page (Expenses block).

#### Method 1: New invoice step 1 (recommended)

1. Go to **Invoices → New invoice** (or a draft's **step 1**)
2. Choose the client, period, and projects
3. Under Hours, review **expenses and project costs** for the period (all billable ones ticked by default)
4. Pending approval shows **Approve** in the row when you may approve; rejected expenses are not listed; non-billable expenses are listed but unticked (ticking bills them without changing the flag)
5. An expense or cost in another currency than the invoice cannot be ticked and is left out of the total: amounts are never converted. Use **Edit expense** in its row to enter the amount in the invoice currency (the original amount can go in the notes)
6. **Create draft** (or save step 1) bills the ticked expenses and costs with the hours

On the draft, the **Expenses** block supports View / Add / Replace receipt, × to remove, and **+ Log an expense** (approved immediately when logged by someone who may approve). **Before you issue** lists expenses still waiting for approval.

#### Method 2: The draft page

1. Open a draft invoice
2. Click **Edit in step 1** to change the period or projects and tick the expenses and costs of that period
3. Entries logged after the draft was created show at the top of the draft: **Add to matching lines**
4. Project goods are added in the **Goods** block (or **More actions → Add goods**)

**Important:** Time entries (logged work hours) always become **Invoice Items**, not Expenses. Use step 1 or the draft page for hours; use expenses only for travel, meals, and other expense-module records.

### 3. Viewing Expenses on Invoices

Expenses appear in several places:

**Invoice Edit View**:
- Expenses section shows all linked expenses
- Read-only fields display expense details
- Unlink button to remove expenses from the invoice

**Invoice View**:
- Dedicated "Expenses" table showing:
  - Title
  - Description
  - Category
  - Date
  - Vendor
  - Amount

**Live Preview Panel**:
- Shows expense count and total
- Updates in real-time as you add/remove expenses

### 4. Invoice Calculations

Expenses affect invoice totals as follows:

1. **Subtotal**: Sum of all items + expenses + extra goods
2. **Tax**: Applied to the subtotal (including expenses)
3. **Total**: Subtotal + Tax

Example:
```
Items:          $1,000.00
Expenses:       $  165.00  (includes $15 expense tax)
Goods:          $  500.00
----------------------------
Subtotal:       $1,665.00
Tax (10%):      $  166.50
----------------------------
Total:          $1,831.50
```

### 5. Unlinking Expenses

To remove an expense from an invoice:

1. Open the invoice in edit mode
2. Find the expense in the Expenses section
3. Click the "Unlink" button (shows an unlink icon)
4. Confirm the action
5. Save the invoice

**Note**: Unlinking an expense does NOT delete it; it simply removes the association with the invoice. The expense will become available for other invoices again.

## Expense States

Expenses can be in the following states:

- **Pending**: Waiting for approval
- **Approved**: Approved and ready for invoicing (if billable)
- **Rejected**: Not approved
- **Reimbursed**: Already paid back to the employee
- **Invoiced**: Linked to a client invoice

Only **approved, billable, and uninvoiced** expenses can be added to invoices.

## PDF and CSV Exports

### PDF Export

Expenses are displayed in the invoice PDF with the following information:
- Expense title
- Description (if available)
- Category
- Vendor (if available)
- Date
- Total amount (including tax)

### CSV Export

Expenses are included in invoice CSV exports with:
- Title with category in parentheses
- Quantity: 1
- Unit price: Total expense amount
- Total: Total expense amount

## API Integration

If you're using the TimeTracker API, you can work with expenses through the following endpoints:

- `GET /api/expenses` - Get all expenses
- `POST /api/expenses` - Create a new expense
- `GET /api/expenses/{id}` - Get expense details
- `PUT /api/expenses/{id}` - Update an expense
- `DELETE /api/expenses/{id}` - Delete an expense
- `POST /api/expenses/{id}/mark-as-invoiced` - Link expense to invoice
- `POST /api/expenses/{id}/unmark-as-invoiced` - Unlink expense from invoice

## Database Schema

The expense-invoice relationship uses the following fields in the `expenses` table:

```sql
invoiced BOOLEAN DEFAULT FALSE          -- Whether the expense is linked to an invoice
invoice_id INTEGER                      -- Foreign key to invoices table
billable BOOLEAN DEFAULT FALSE          -- Whether the expense can be invoiced
```

The relationship is defined in the models as:
- `Invoice.expenses` - Dynamic relationship to get all expenses for an invoice
- `Expense.invoice` - Relationship to get the invoice for an expense

## Best Practices

1. **Mark expenses as billable**: Only expenses marked as billable will appear in the invoice generation interface
2. **Approve expenses first**: It's recommended to approve expenses before adding them to invoices
3. **Include detailed descriptions**: Add vendor and description information to help clients understand the charges
4. **Use appropriate categories**: Categorize expenses correctly for better reporting and clarity
5. **Track receipts**: Upload receipts for expenses to maintain proper documentation
6. **Review before finalizing**: Check the expense section in the live preview before sending invoices

## Troubleshooting

**Q: I don't see any expenses when generating from time/costs**

A: Ensure that:
- The expenses are marked as billable
- The expenses are approved
- The expenses are associated with the correct project
- The expenses haven't already been invoiced

**Q: I don't see billable time entries when generating from time/costs**

A: Time entries are listed under **Unbilled Time Entries**, not under expenses. Ensure that:
- The invoice project matches where time was logged
- Entries are billable and the timer is stopped (not running)
- Entries are not already on this or another invoice for the client
- The entry's date is inside the invoice period on step 1

**Q: Multiple time entries are merged into one line and descriptions are lost**

A: On step 1, set **Show hours as** to **one line per entry** (or another layout). Use **Line description** with placeholders such as `{note}` so each entry's text is kept. The project's last layout is remembered for next time.

**Q: The invoice total doesn't include my expense**

A: Make sure you've saved the invoice after adding the expense. The totals are recalculated when you save.

**Q: Why can't I issue or send a draft?**

A: It has an expense or a project cost in another currency. This happens when the invoice currency changes after the expense was added. The draft names each one at the top and leaves it out of the total. Enter its amount in the invoice currency, or take it off the invoice. Invoices that are already issued do not change.

**Q: Can I edit expense details from the invoice?**

A: No, expense details are read-only when viewing them on an invoice. You must edit the expense directly from the Expenses section. A draft that bills the expense takes the new amount at once.

**Q: What happens if I delete an invoice with expenses?**

A: The expenses are automatically unlinked and become available for other invoices. The expenses themselves are not deleted.

## Future Enhancements

Potential future improvements to the expense feature:

- Bulk expense import
- Expense templates
- Automated expense categorization
- Integration with accounting systems

## Related Documentation

- [Expense Management Guide](EXPENSE_MANAGEMENT.md)
- [Invoice Creation Guide](INVOICE_CREATION.md)
- [PDF Customization](PDF_LAYOUT_CUSTOMIZATION.md)
- [API Documentation](API_DOCUMENTATION.md)
