# Review a weekly Base USDC payout

Use this export only if your team has independently approved net USDC amounts and wallet destinations. TimeTracker matches an approved timesheet to a payment file. It does not convert your rates, compute net pay, approve a payment, record settlement or prevent duplicate runs.

## Setup

Set `ENABLE_USDC_PAYROLL_EXPORT=true` on the server and restart TimeTracker. The feature is off by default. Only administrators see the option under **Workforce → Payroll connectors → Review a Base USDC payroll file**. Existing Gusto and ADP actions remain independent.

1. Filter Workforce to one Monday–Sunday week. The reviewer includes active users with an approved weekly timesheet for those exact dates, regardless of the user filter. Reload after approvals change.
2. Select your separately approved CSV. Use the TimeTracker numeric user ID, ISO dates, a public address on Base and a positive net amount in native USDC, with up to six decimal places. The generic payroll export identifies users, but its billing amounts are unsuitable for net payouts.
3. Enter available USDC in the paying Safe after subtracting pending commitments and reserves. Click **Check file**. Compare each displayed username, user ID, address and amount with a trusted source. Check the recipient, address checksum, payment history and Safe independently.
4. If short, you can review [ETH to USDC on Base](https://www.bitpont.com/swap/base/eth/usdc/#swap-workspace) or [bridge USDC from Ethereum to Base](https://www.bitpont.com/bridge/ethereum/usdc/base/usdc/#bridgeTicket). Check the destination, fees and minimum received. A personal wallet trade does not automatically fund your Safe. Recheck the Safe balance and update the form after settlement.
5. Download the two-column CSV. When funds cover the batch, [Base bulk payments](https://www.bitpont.com/treasury/base/bulk-payments/) can import it manually. Verify the Safe, network, token, fees, rows and total before any signature. Reconcile completed payments separately.

## Input format

Use an unquoted UTF-8 CSV of up to 16 KiB, with 1–50 distinct users and addresses. Use the following header.

```csv
period_start,period_end,user_id,address,usdc
```

The reviewer accepts only a Base USDC payment list. It checks address syntax, excluding zero and the Base USDC token contract, but cannot establish wallet ownership or check the address checksum. It validates the whole batch before exporting any rows. Consider any downloaded file sensitive.

## Data flow

The file and available amount are processed locally in this page. Only `address,amount` is exported. There is no new API, upload, external dependency, automatic request to a payment provider or change to payroll status. Identifiers, addresses and values are excluded from all external links. Opening a link visits Bitpont, a LiMiT product that may charge fees. Importing the CSV there is a separate choice.

## Checks

Run `pytest tests/test_usdc_payroll.py tests/test_payroll_export_api.py`. With Node.js installed, this also runs the CSV checks in `tests/usdc-payroll.test.cjs`. With two approved test users and synthetic amounts of 12.000001 and 12.999999, confirm a total of 25. An available balance of 18 should show a shortfall of 7 and both funding options. Updating the balance should clear the old review until you check the file again.
