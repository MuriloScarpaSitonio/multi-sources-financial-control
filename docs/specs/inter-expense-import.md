# Importing Inter expenses

Use the [B3 import flow](../../react/src/pages/private/Assets/ImportB3/index.tsx) in **Despesas**. Upload the files, review the preview and select **Aplicar**. The Inter preview lets the user change the proposed name, category and personal share before saving.

[Interactive review mockup](inter-review.html) · Starts at the preview with fictional data. All edits stay in memory. **Simular aplicação** shows the result without contacting Django or Jev.

**Try the mockup.** Open the downloaded HTML file locally. In **Revisar**, choose a category for the stationery shop. Return to **Despesas** and enter `48/2` in the calculator inside **Valor** for the book purchase. Check that the three installments now total R$ 72,00 and select **Simular aplicação**. The mockup shows seven purchases and two additional installments. **Reiniciar** restores the original examples.

## 1. Upload

In **Despesas**, select **Importar do Inter** between **Despesa** and **Filtrar** on the [toolbar](../../react/src/pages/private/Expenses/Table/ToopToolBar/index.tsx). Reuse B3's full-screen dialog and [file drop area](../../react/src/pages/private/Assets/ImportB3/FileDropArea.tsx). Select an active bank account and upload a card CSV, checking OFX or both. Use OFX for checking because the importer requires a transaction ID for each entry.

Validate the contents before preview. The card CSV has the headers `Data`, `Lançamento`, `Categoria`, `Tipo` and `Valor`. If the user drops the checking CSV or PDF, direct them to the checking OFX and keep any valid card file in place.

| Entry | Treatment |
| --- | --- |
| Card purchases and fees | Use the purchase date and **Cartão de crédito**. |
| Outgoing Pix and debit purchases | Use the account holder's configured expense source. Allow skipping transfers. |
| Card bill payments, investment movements, incoming Pix, refunds and other credits | Exclude. Never create revenue. |
| Unrecognized debit | Show the original text and the existing expense form's **Fonte** selector on that row. Require a valid source and category before import. |

Start with new spending. Preview can identify a possible duplicate of an existing expense. It never updates a manual expense or a recurring schedule. Keep separate purchases separate.

### How Django identifies the payment method

Several kinds of OFX debits can share the `PAYMENT` label. Use the sign of `TRNAMT` and the text in `MEMO` to distinguish them. Match labels without regard to case or accents and retain the original text for review.

1. Exclude credits first. This also excludes returned Pix payments.
2. Match the complete label before the first colon. Map `Pix enviado` to Pix and `Compra no debito` to debit card. Resolve the exact active source name for the user, including `PIX` or `Pix`.
3. Exclude the known B3, Tesouro, fixed-income and global investment entries. For `Pagamento efetuado`, check that the description identifies the Inter card bill before excluding it.
4. Show **Fonte** only if the payment method cannot be resolved.

For the card CSV, exclude `PAGTO DEBITO AUTOMATICO` regardless of sign. Inter can label it `Compra à vista` with a positive or negative amount. Exclude other nonpositive amounts as credits. Keep positive purchases and fees, and use the invoice's `Categoria` as a suggestion for classification.

## 2. Preview

Show each bank description and original amount beside the proposed expense. Edit the name, category and share inline. Keep the original values visible on narrow screens by stacking the fields within each row. Use the [B3 report filters](../../react/src/pages/private/Assets/ImportB3/B3ImportReport.tsx) with three views.

| View | Contents |
| --- | --- |
| **Despesas** | Every purchase included in this batch. A plain × (**Ignorar**) removes one purchase from the current preview. |
| **Revisar** | Included rows with missing fields or uncertain suggestions. Only missing or invalid required values block apply. |
| **Ignoradas** | Reasons for exclusions. **Incluir** restores a removed purchase, a possible duplicate or a later installment. Payments, credits and exact import ID matches stay read-only. |

Filters only change visibility. The footer always shows the entire batch's expense count and reviewed amount, with future installments counted and totaled separately. **Revisar** includes expenses with missing required fields. **Aplicar** stays disabled until all included expenses are valid, even when viewing just one file.

**Possible duplicates.** After skipping rows already imported by ID, look for expenses without a bank ID for the same user, account, purchase date and payment source. Compare amounts first, then check for half shares rounded to the cent. For installments use the total of the complete saved schedule and the date of the first installment. For a 1/N bank charge, multiply the installment amount or half share by N. Reserve these individual matches first.

For remaining ordinary charges, check whether two distinct charges at the same normalized merchant add up exactly to a saved expense dated on either purchase date. Check same-day pairs first, then pairs on consecutive calendar days. Both charges must use the same account and payment source as that expense. Each expense can explain one individual charge or one pair. Show both charges separately under **Ignoradas** with the other charge’s date and amount. Each keeps its own **Incluir** action.

Place likely matches at the top of **Ignoradas** under **Possível duplicata**, showing the saved expense beside the bank text. Skip Jev for these rows. **Incluir** allows a new purchase to be entered separately if the match is wrong. Applying the batch never links or edits the earlier expense.

**Names and categories.** Apply learned merchant preferences first. For each field still open, let [Jev](https://docs.typesafe.ai/primitives/choice) suggest a value independently. For example, food delivery orders can share a category while having different names. Both fields remain editable until **Aplicar**.

**Confidence in the preview.** Prefill each suggestion. Highlight only low-confidence fields for review. If Jev returns no match or is unavailable, use the cleaned merchant text for an unresolved name and leave an unresolved category blank. A missing category must be filled before importing that expense. Confidence stays in the preview. The default cutoff is 0.8.

**Historical context for Jev.** Start with the previous 24 months of card, debit and outgoing Pix expenses for the selected account. Exclude fixed expenses and installments after the first. Group descriptions locally, ignoring differences in case, accents and whitespace. For each merchant, rank eligible names by how many whole words they share with the merchant, ignoring accents, case and common Portuguese connecting words. Break ties by frequency and then most recent use. Offer up to 100 distinct names per merchant plus a no-match option. Include all active expense categories with representative examples where available, even if a category has no names in the top 100.

**Privacy.** Jev is optional. The [adapter](../../django/expenses/integrations/inter/jev.py) omits the files, amounts, dates, account identifiers and Pix recipients. Merchant names, bank category hints and historical labels can still contain personal information. Review the provider’s retention settings before enabling suggestions.

**Shared purchases.** To split a charge, open the [calculator](../../react/src/design-system/components/forms/AmountCalculator.tsx) inside **Valor**. It opens with the current amount and keyboard focus. Update the expense, installment schedule and totals as the user types or taps the keypad. Show **Restaurar valor original** only while the amount differs from the original. A name or category correction can also be applied to matching merchants in the preview. Keep each amount independent.

**Installments.** Include 1/N and generate the monthly schedule from the purchase date. Inter supplies one installment and the [expense repository](../../django/expenses/adapters/sql.py) expects the total. For a R$ 48,00 installment marked 1/3, entering `48/2` sets the personal share to R$ 24,00. Django passes R$ 72,00 to the repository for three monthly expenses of R$ 24,00. Show the schedule before applying. The first charge alone cannot establish a rounding difference in the last installment.

Leave 2/N onward out by default. If the user includes a missing installment, propose a single expense with an editable date. Derive it from the original purchase date plus the installment number minus one in calendar months, using the [existing schedule](../../django/expenses/adapters/sql.py). For a purchase on 31 October, installment 2/5 falls on 30 November and 3/5 falls on 31 December. Never restart the schedule.

## 3. Apply

Follow [B3's batch behavior](../../django/variable_income_assets/integrations/b3/import_service.py). Preview leaves no persistent changes. On **Aplicar**, validate the reviewed entries and use [ordinary expense creation](../../django/expenses/serializers.py) in one transaction. Roll back the batch on failure. The existing [balance rules](../../django/expenses/service_layer/handlers.py) and [card billing task](../../django/expenses/service_layer/tasks/bank_account.py) continue to apply.

Imported expenses start with `is_fixed=False`. Save confirmed merchant preferences on apply. Later expense edits follow the ordinary expense workflow. There is no ongoing link to maintain or Jev call on save.

### API and review flow

Add one multipart `POST expenses/inter_import` action to [ExpenseViewSet](../../django/expenses/views.py), with the same permissions as manual expense entry. Follow the [B3 dialog](../../react/src/pages/private/Assets/ImportB3/index.tsx) by keeping the files and edits in memory while the dialog is open. A change of account or files requires a fresh preview. No draft table is needed.

| Request | Client sends | Django returns |
| --- | --- | --- |
| Preview · `dry_run=true` | Active account ID and one or both files | Per-file rows with a stable row key, original details, proposed values, field confidence when available, and reasons for exclusions or errors. |
| Apply · `dry_run=false` | Same account and files plus a JSON list of the rows to create, each with its row key and final description, category, source, date and personal share | Counts of imported purchases, additional installments and skipped entries, or errors tied to the affected rows. |

**Preview.** Django parses the files and checks eligibility before calling Jev. Resolve learned fields locally. Ask Jev only about unresolved fields on eligible rows, reusing answers for identical merchant inputs within this preview. A failed request leaves those fields available for manual review. Changing a value or splitting a charge does not trigger another call.

**Apply.** React sends the final values for every included row, even when the user accepted the suggestions unchanged. Django reparses the files, derives the IDs and installment terms itself, and matches the submitted keys to the source rows. Only submitted rows may be created. Excluding a purchase affects this batch alone. Check account ownership, active categories and sources, valid amounts and eligibility again. Reject unknown or repeated keys. A row already imported since preview is reported as skipped.

If validation fails, keep the reviewed values in the dialog and identify the row and field to fix. A successful apply refreshes the expense list, reports and account balance. The summary distinguishes purchases from generated expenses so a first installment never looks like several separate purchases.

## Database design

The design calls for one Django migration to add one column to [Expense](../../django/expenses/models/expenses.py) and create one merchant preference table. No backfill, import history table or changes to bank accounts, revenues or assets.

### Existing table · `expenses_expense`

Add `external_id` as nullable text. Create a unique index on `(bank_account_id, external_id)` where `external_id IS NOT NULL`. Existing and manual expenses keep a null ID. The same ID can appear in different accounts.

| File | Source of `external_id` |
| --- | --- |
| Checking OFX | Inter's `FITID` |
| Card CSV | A deterministic ID derived from the original purchase date, normalized merchant text, amount, installment number and count, and occurrence number among otherwise identical rows |

Compute IDs from the original file before edits or splits. As in [B3's trade importer](../../django/variable_income_assets/integrations/b3/handlers.py), skip existing matches automatically. Check the selected account during preview and again on apply. Renaming an expense or changing its amount leaves its ID unchanged.

For installment purchases, store the source ID on the first expense only. Future expenses created from that row keep a null ID and share the existing `installments_id`. An explicitly imported standalone installment gets its own source ID. Deleting the expense that holds the ID makes that source row eligible for import again.

The card CSV has no bank-issued purchase ID. Counting occurrences preserves identical purchases in a full invoice, but partial exports can leave them indistinguishable.

### New table · `expenses_expensemerchantpreference`

One row per user and normalized merchant, shared across that user's accounts. Enforce `UNIQUE (user_id, merchant)`. Derive the merchant key from the original bank text before renaming. Keep separate keys for distinct businesses that share part of a name, such as `POSTO EXEMPLO` and `MERCADO EXEMPLO`.

| Column | Type and constraints | Meaning |
| --- | --- | --- |
| `id` | BigAutoField, primary key | Django row ID |
| `user_id` | Required FK to CustomUser, CASCADE | Owner |
| `merchant` | Text, required, nonempty | Normalized merchant |
| `description` | Varchar(300), nullable | Last confirmed expense name |
| `description_streak` | Integer ≥ 0, default 0 | Consecutive purchases with that name |
| `category_id` | Nullable FK to ExpenseCategory, SET_NULL | Last confirmed category |
| `category_streak` | Integer ≥ 0, default 0 | Consecutive purchases with that category |

Only use active categories belonging to the same user. Treat a deleted or absent category as unknown. There is no foreign key from a preference to an individual expense.

### Learning rule

On **Aplicar**, update the merchant row in the same transaction as the expenses. Process newly imported purchases in purchase-date order, breaking ties by file order. Count each purchase once, even when it generates multiple installments. Ignore previews, skipped rows, repeat imports and later edits.

Track each field independently. The first confirmed value starts at 1. A match increments its count. A change replaces that value and restarts only its count at 1. Reuse a field once its count reaches 2. Otherwise use the ordinary preview suggestions for that field.

| Confirmed delivery order | Stored description | Name streak | Stored category | Category streak |
| --- | --- | ---: | --- | ---: |
| First | Hambúrguer | 1 | Alimentação | 1 |
| Second | Pizza | 1 | Alimentação | 2 |
| Third | Sushi | 1 | Alimentação | 3 |

These are successive states of one row. The next preview reuses **Alimentação** and leaves the name open to suggestion.

## Verification examples

| Scenario | Expected result |
| --- | --- |
| Preview a card CSV with a single purchase, a first installment (1/3), a later installment (2/3) and an automatic card payment | Include the purchase and first installment. The later installment is optional. The card payment stays excluded. |
| Preview an OFX with an outgoing Pix, debit purchase, incoming Pix and investment | Include the two purchases. Create no revenue. |
| Apply both examples to an empty account with valid sources and categories | Four purchases and two future installments create six expenses. |
| Import the same OFX again with an extended date range | Skip the previously imported entries by ID. Review only new eligible entries. |
| Select a later installment from a 31 October purchase | Adding 2/5 alone proposes one expense for 30 November. |
| Change the suggested name, split the charge, exclude a second row and apply with Jev offline | Save only the reviewed first purchase at the chosen share. No second prediction or preference update for the excluded row. |
| A category becomes inactive between preview and apply | Identify the affected row, keep the edits and save nothing until corrected. |
| Apply the same invoice twice, including a renamed, split purchase and two identical purchases | Preserve both identical purchases. The second apply creates no expenses or schedules. |
| Compare an import with equivalent manual entry | Same values, dates, installment schedule and balance effect. |
| Cancel or fail validation | No expenses, balance changes or preferences saved. |

Use synthetic fixtures for automated tests. Keep personal exports out of the repository.

## Local configuration

Apply Django migration `expenses.0023_inter_import` before using the updated app. The importer and merchant preferences work without Jev.

Create an API key in the [TypeSafe console](https://console.typesafe.ai/). Set `TYPESAFE_API_KEY` in `django/.env` and restart Django to enable Jev suggestions. [Zero data retention](https://help.typesafe.ai/articles/9520184411) is managed separately by TypeSafe.

Set `INTER_JEV_CONFIDENCE` to adjust the review threshold. The adapter skips Pix recipients, unknown payment methods, and labels outside its text filter. Pix history can affect ranking only for names already found in card or debit history. A preview can send merchant text, bank category hints and historical labels, including custom names. The text filter cannot reliably distinguish a person's name from a store name. Keep Jev disabled if those labels are sensitive.
