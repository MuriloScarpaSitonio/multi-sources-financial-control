# Inter USD trade import and historical PTAX for IRPF

**29 December 2026 · Implementation notes**

Import one Inter Securities trade confirmation from **Ativos**. Keep one transaction per fill. For portfolio tracking, only same-day sales in the uploaded PDF fund its purchases. For IRPF, look up historical PTAX when generating the report for **all USD transactions**, including existing and manually entered trades.

The importer writes the portfolio rate to `Transaction.current_currency_conversion_rate`. The report reads the original transaction amounts and dates. It never changes stored rates or recalculates portfolio balances in the database. No second exchange-rate field, migration, cash ledger or manual matching of purchases to sales is needed.

## Why IRPF needs a separate calculation

The portfolio follows the dollars through reinvestment. A rate carried from CHTR into URA can describe the history of those dollars even when it differs from the rate on URA's purchase date. Using that rate in the IRPF report would change the BRL proceeds reported for CHTR and the BRL acquisition cost reported for URA.

| Official source | Exact wording | Relevance to the report |
| --- | --- | --- |
| [Lei nº 14.754/2023, art. 3º, § 1º, II][law] | “variação cambial da moeda estrangeira” | The definition of income from foreign financial investments includes exchange-rate variation. |
| [Art. 3º, § 2º][law] | “inclusive de variação cambial sobre o principal, no resgate, na amortização, na alienação, no vencimento ou na liquidação das aplicações financeiras” | A sale (*alienação*) is among the events at which the law recognizes gains. |
| [Receita Federal, question 21, p. 15][faq] | “custo de aquisição em reais de cada ativo” | Calculate BRL cost separately for each asset. The purchase and sale quotes are specified [below](#historical-ptax-in-the-irpf-report). |

We apply these passages to the CHTR sale even when the proceeds stay in USD. Neither passage specifically discusses immediate reinvestment in another security. The same-day funding assumption and the portfolio carry-over formula are application choices.

## What the user sees

1. In the [Assets toolbar](../../../react/src/pages/private/Assets/Table/TopToolbar/index.tsx), **Importar** opens B3 by default. Open the arrow menu and choose **Inter Securities · Renda variável EUA** to upload a single PDF of USD buys and sells. Reuse the [shared dialog](../../../react/src/pages/private/Assets/Import/TradeImportDialog.tsx) layout and [file drop area](../../../react/src/pages/private/Assets/Import/FileDropArea.tsx) with single-file selection. Leave B3's multiple-file behavior intact.
2. **Pré-visualizar** runs the import with `dry_run=true`. Use the [shared report](../../../react/src/pages/private/Assets/Import/ImportReport.tsx) to show trade actions, skipped symbols and errors. Include the USD price, portfolio rate and rate source in the trade details.
3. Edit or supply a missing portfolio rate in the **Cotação do dólar no dia da transação** field on the transaction’s table row. The row shows the side, quantity, price and trade date. Hover over the info icon in the field to see the rate source. The preview refreshes automatically. Restore an individual rate to undo an edit. Returning to file selection clears edits.
4. Offer **Voltar** and **Aplicar** as in B3. **Aplicar** resubmits the file with `dry_run=false`, shows the resulting report and refreshes the assets, transactions, reports and indicators. The applied report displays the saved rate in the same column, with the same label and source tooltip. Disable the button while the request is pending.

## Worked example

The 23 December 2026 confirmation lists seven executions across two trade pages. The example assumes CHTR's average rate immediately before the sale was 5.59 BRL/USD. The importer calculates this from the user's history.

| Symbol | Action | Individual quantities | USD unit price | Approx. USD total | Portfolio rate |
| --- | --- | --- | ---: | ---: | ---: |
| CHTR | Sell | 7 + 0.35123642 | 176.841 | 1,300.00 | 5.59 |
| URA | Buy | 20 + 12 + 0.6919179 | 30.5886 | 1,000.00 | 5.59 |
| NXE | Buy | 59 + 0.13881644 | 7.4386 | 439.91 | 5.59 |

The table groups fills for readability. With all three assets registered and no prior matches, the preview reports seven new trades and applying creates seven transactions. The same rate covers the extra USD 139.91 of purchases. Earlier URA and NXE buys retain their original rates. Each position's average changes as the new purchases enter its cost basis.

For IRPF, value the CHTR sale separately from the URA and NXE purchases under [art. 3º, § 2º][law] and [question 21][faq]. The PDF shows a **23 December trade date** and **24 December settlement date**. Following the FAQ's dates would use 23 December for the purchases and 24 December for the sale proceeds. The app uses 23 December for both as an agreed approximation. This can change the reported BRL result.

## Portfolio rate rules

The rules below provide defaults. A manual rate applies only to the selected execution. For example, changing the 12-share URA purchase to 5.40 leaves the other two URA purchases, NXE purchases and CHTR sales at 5.59. Editing a sale leaves the opening basis used for other trades that day unchanged. Later dates use the saved purchase costs. IRPF continues to use [historical PTAX](#historical-ptax-in-the-irpf-report).

Group the uploaded PDF's fills by trade date and process dates chronologically. Count each sale in the PDF once, even if it was already saved. Ignore sales absent from the PDF. If the PDF shows only purchases for a date, use that day's PTAX.

| Trades on a date | Rate stored on each new fill |
| --- | --- |
| Sale, with or without purchases | That asset's average portfolio rate immediately before the sale. |
| Purchases on a day when the user sells one asset | All purchases inherit the sold asset's rate, including any amount above the sale proceeds. |
| Purchases on a day when the user sells several assets | Each purchase gets the average of the sold assets' rates weighted by their respective gross USD proceeds. Each sale retains its own rate. |
| Purchases only | Use that date’s PTAX `cotacaoCompra`. |

For example, selling USD 600 at 5.20 and USD 400 at 5.60 gives every purchase that day a rate of **5.36**. Calculate `sum(quantity × price × sale_rate) / sum(quantity × price)` across sell fills. Use positive quantities and decimal arithmetic throughout. Round only the final stored rate to the [model's two decimal places](../../../django/variable_income_assets/models/write.py).

Derive the seller's average from the open position's remaining BRL cost divided by remaining USD cost. Replay prior transactions in date and ID order, using portfolio prices and stored rates. A partial sale reduces both costs proportionally. A full sale clears both. A subsequent purchase starts a new position. Apply each date through the shared writer before computing the next date’s opening basis. Only successful writes carry forward. Exclude future transactions, closed positions and IRPF-only bonus values.

## Import behavior

Follow [B3 negociações](../../../django/variable_income_assets/integrations/b3/handlers.py#L787) without a position file. Inter supplies the PDF reader and the USD rate calculation. Both brokers use [the shared trade handler](../../../django/variable_income_assets/integrations/trades/handlers.py) for matching, duplicate detection, writes and reporting. Each broker can load independently of the other.

DRF’s `InterImportSerializer` accepts a single `file` and one explicit `dry_run` flag on multipart `POST assets/inter_import` alongside the [B3 action](../../../django/variable_income_assets/views.py). As in the [B3 import service](../../../django/variable_income_assets/integrations/b3/import_service.py), run the same transaction on preview and apply. Roll it back for preview. Apply runs against the current database and returns the actual actions.

- **Manual portfolio rates.** Both requests accept an optional multipart `rate_overrides` field containing a JSON array. DRF validates each entry's `fill_id` and two-decimal `rate`. Number executions from 1 in PDF order before sorting, grouping or omitting saved trades. This keeps identical executions distinct. Send only edited executions. A manual purchase rate works even when PTAX is unavailable.
- **Parsing.** Use `pypdf` to match the cells on each page to that page’s column headings. [Pydantic models](../../../django/variable_income_assets/integrations/inter/schemas.py) validate the confirmation, pages and trades. Read Symbol, Action, Quantity, Price and Trade Date (MM/DD/YYYY). Map Buy and Sell to the domain actions and convert negative sell quantities to their absolute values. Preserve fractional precision. Ignore fees, credits, net amounts, page headers and disclosures. Exclude dividends, positions and cash movements.
- **File errors.** Reject multiple files, unreadable or unrelated PDFs and documents without a recognizable trade table. If the parser cannot reliably separate all executions, stop before applying a partial interpretation. Report the page and issue where possible. Keep account details and raw PDF text out of logs and fixtures.
- **Asset matching.** Group fills by symbol. Load the user's USD assets in ID order and take the first match per symbol, following B3's code lookup. The confirmation contains no positions, so a missing symbol produces one `skipped` action (**Ignorado**, “ativo não cadastrado”) for the entire group. Continue with the next symbol.
- **Duplicates.** Use [the saved transaction set](../../../django/variable_income_assets/integrations/trades/handlers.py#L30) per asset. If action, date, quantity and price already match a saved transaction, omit that fill from the actions. Identical fills within a new file are both imported when the key was absent before the run.
- **Writes.** Process each symbol's fills chronologically through DRF’s [ImportedTransactionSerializer](../../../django/variable_income_assets/serializers.py), which checks quote availability and inherits transaction validation and writes from `TransactionListSerializer`. The shared writer uses a savepoint per fill. Return `transaction_created` on success. On a serializer validation error, roll back that fill, report `error` (**Erro**) with the transaction and reason, and continue. A rejected sale does not block other trades. Unexpected failures roll back the batch.

### Other cases

| Case | Behavior |
| --- | --- |
| Purchase and sale of the same symbol on one date | Use the opening average rate. Leave quantity validation to the same transaction serializer as B3. |
| No seller has an opening rate | Use the purchase date’s PTAX. Missing symbols still get one skip per symbol. A sale with a known opening rate contributes to same-day purchases even if the serializer rejects that sale. |
| Missing daily quote or unavailable PTAX service during import | Identify the missing date and quote. Each affected purchase remains an error until the user supplies its rate. |

## Historical PTAX in the IRPF report

The [IRPF command](../../../django/variable_income_assets/management/commands/irpf_report.py) calls [print_irpf_infos](../../../django/variable_income_assets/scripts.py). Build one read-only calculation for the user's USD transaction history through the report year, including earlier acquisitions. Select by currency so the same rules apply to USD holdings across asset types and import sources. Preserve BRL calculations and the separate passive-income records.

Use the [BCB daily dollar series](https://dadosabertos.bcb.gov.br/dataset/dolar-americano-usd-todos-os-boletins-diarios). Request date ranges in batches. Validate BCB timestamps and each side of the quote with [Pydantic](../../../django/variable_income_assets/integrations/ptax.py), index quotes by date and reuse them within the run. The existing [FIRE fetcher](../../../django/variable_income_assets/fire_returns/sources.py) retains only month-end selling quotes. The [integration helper](../../../django/variable_income_assets/integrations/helpers.py) returns the current rate. Neither result supplies daily historical quotes.

### Quote selection

[Lei nº 14.754/2023, art. 3º, §§ 1º–2º][law] establishes the [basis for including exchange-rate variation](#why-irpf-needs-a-separate-calculation). Receita Federal explains which quote to use in *Variação cambial de aplicações financeiras*, question 21.

| IRPF amount | Receita Federal's wording | BCB field and date used by the app |
| --- | --- | --- |
| Acquisition cost | [Question 21, p. 15][faq] — “cotação de compra […] na data da compra” | `cotacaoCompra` on the purchase date. |
| Sale proceeds | [Question 21, pp. 15–16][settlement] — “cotação de venda […] na data da liquidação da operação” | `cotacaoVenda` on `operation_date`, the [trade-date approximation](#worked-example) for settlement. |

Preserve published precision until monetary totals are displayed. If PTAX is unavailable, generate the report for unaffected assets and flag each affected asset with the missing date and quote. If an affected month cannot be classified, label gains from the remaining exempt months as partial and omit the annual declaration instruction for that category.

### Report calculations

| Report output | How historical rates enter the calculation |
| --- | --- |
| Portfolio at year-end | Apply the [purchase quote from question 21][faq] to `irpf_price × quantity`, including declared bonus cost. Preserve the existing comparison between the two cost methods. Both USD calculations use historical quotes. |
| Partial and full sales | For each sale under [art. 3º, § 2º][law], compare BRL proceeds with BRL cost as described in [question 21][settlement]. Replay trades chronologically, deduct the proportional cost of the shares sold and reset the position after a full sale. Recalculate closed positions from transactions and leave stored portfolio results untouched. |
| Monthly sales and results | Aggregate the same converted proceeds and realized results. Bypass the portfolio-rate totals in [historic(), partial sales and closed operations](../../../django/variable_income_assets/models/managers/write.py) for USD report calculations. Never double-count a sale. |

Rerunning historical reports can change the figures for existing trades. The database, other portfolio reports, manual entry and B3 import stay unchanged. This design addresses FX calculations only. It leaves the report's existing tax categories, thresholds and coverage of sales sections unchanged.

## Review checks

- A sanitized confirmation with the example's seven fills previews seven rows, writes nothing on preview, saves seven rows on apply and creates zero on retry. Identical fills retain their multiplicity.
- Test one sale, multiple sellers with unequal proceeds, excess purchases, a date with only sells and a backdated import. A purchases-only PDF uses PTAX even when a same-day sale exists in the database. Reordering rows never changes the rate. Another user's holdings never contribute.
- Mirror the [B3 trade tests](../../../django/variable_income_assets/tests/integrations/test__b3_handlers.py#L792-L825). A missing symbol with multiple fills produces one **Ignorado**. A sale exceeding holdings produces one **Erro** and other valid trades still import. Already saved matches produce no actions. Check that apply uses the same rules if another trade was saved after preview.

- In the [IRPF portfolio tests](../../../django/variable_income_assets/tests/test_irpf_portfolio.py), use distinct buy, sell and carried rates. Check the [question 21 quote directions][faq] separately from the trade-date approximation. Cover manual and imported buys, a bonus, partial sale, full close and reopening across years. Verify both portfolio calculations, sale totals, realized results and unchanged stored data. A missing quote must flag the affected asset and leave other assets in the report.
- Verify single-file selection, preview status and rate sources, pending button state, and refreshed holdings after apply. Keep the original B3 flow working.

[law]: https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2023/lei/l14754.htm
[faq]: https://www.gov.br/fazenda/pt-br/acesso-a-informacao/perguntas-frequentes/tributacao-offshore/perguntas-e-respostas-offshores-in-rfb-2-180-22-05-24.pdf#page=15
[settlement]: https://www.gov.br/fazenda/pt-br/acesso-a-informacao/perguntas-frequentes/tributacao-offshore/perguntas-e-respostas-offshores-in-rfb-2-180-22-05-24.pdf#page=16
