# Inter USD trades and historical PTAX implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Import Inter trades through the B3 workflow, preserve the portfolio's dollar cost through reinvestment and calculate IRPF independently from daily PTAX.

**Architecture:** Give the report and importer a common source of daily quotes. Make the report independent of portfolio rates before enabling Inter. Both brokers use the common trade records and handlers in `integrations/trades/` and the report in `Assets/Import/`. Each broker owns its parser and import rules.

**Tech Stack:** Django, Django REST Framework, PostgreSQL, Decimal, pypdf, pytest, React, TypeScript, Material UI, TanStack Query and Vitest.

**Spec:** [Inter USD trade import and historical PTAX for IRPF](../specs/2026-12-29-inter-usd-trade-import-design.md)

## Global constraints

- One confirmation PDF. One transaction per execution. Only sales in that PDF on the same trade date can fund purchases.
- Follow B3 negociações without a position workbook. Preserve its per-symbol skips, per-fill errors, duplicate checks, preview rollback and apply behavior.
- Record the portfolio rate in `current_currency_conversion_rate` at two decimals. Keep PTAX precision through the IRPF calculation. No schema changes, cash tracking, backfill or writes from the report.
- Scope each report to the selected user and cover all their USD transactions, including manual trades and closed positions. Preserve BRL calculations, passive income, existing tax categories and thresholds.
- Use a synthetic confirmation. Keep account details, real PDFs and database dumps out of fixtures, logs and commits.
- Backend paths below are relative to `django/variable_income_assets/` unless prefixed with `django/`. Run backend commands from `django/`. Frontend paths are relative to `react/src/pages/private/Assets/`. Run frontend commands from `react/`.

## Review focus

- A missing quote for one symbol must leave unaffected assets usable and identify incomplete totals (tasks 1–2).
- A sale followed by reopening the position must preserve the sale result and start a fresh basis (tasks 2 and 5).
- Repeated page headings and a fractional sell on a second page must preserve all executions (task 3).
- A previously imported sale still present in the PDF must count once when pricing a new purchase, without creating another sale (tasks 4–6).
- Saving a trade manually after preview must cause apply to skip the saved match using normal B3 rules (tasks 6–7).

---

## Why the report changes first

[Lei nº 14.754/2023, art. 3º, § 1º, II][law] includes “variação cambial da moeda estrangeira”. [Art. 3º, § 2º][law] covers gains “inclusive de variação cambial sobre o principal” and names “na alienação” among the events. [Receita Federal, question 21, pp. 15–16][faq] uses the “custo de aquisição em reais de cada ativo”. A rate carried from CHTR into URA preserves portfolio history but could change both the reported sale proceeds and the next acquisition cost.

| Report amount | Official wording | Implementation |
| --- | --- | --- |
| USD purchase | [Question 21, p. 15][faq] — “cotação de compra […] na data da compra” | Use `cotacaoCompra` on the purchase date. |
| USD sale | [Question 21, pp. 15–16][settlement] — “cotação de venda […] na data da liquidação da operação” | Use `cotacaoVenda`. The app approximates settlement with `operation_date`. |

Keep the source links, article numbers and short Portuguese excerpts beside the report's rate selection and the tests that verify it. State explicitly that the date approximation is an application choice. The example trades on 23 December 2026 and settles on 24 December. The app uses 23 December for both. The portfolio carry-over rule is also an application choice.

### Task 1. Retrieve daily PTAX

**Files:** Create `integrations/ptax.py` and `tests/integrations/test__ptax.py`. Reuse the request and URL conventions in `fire_returns/sources.py`.

**Interface:** `fetch_daily_ptax(days: set[date]) -> dict[date, DailyPtax]`. Each `DailyPtax` holds `buy` and `sell` as `Decimal | None`. An absent day or side means unavailable.

- [ ] Write `test_daily_quotes_preserve_both_sides` with a mocked BCB response. Assert `quotes[day].buy == Decimal("5.1234")` and `quotes[day].sell == Decimal("5.1240")`. Test two days in one month, repeated requests for a date, empty input and a failed date range alongside a successful range.
- [ ] Run `uv run pytest variable_income_assets/tests/integrations/test__ptax.py -q` and confirm the daily provider is missing.
- [ ] Implement [BCB daily quotes][bcb] with `CotacaoDolarPeriodo`, selecting `dataHoraCotacao,cotacaoCompra,cotacaoVenda`. Validate the response, timestamps and decimal quotes with Pydantic. Keep each valid side when the other is missing. Batch requested dates by year, retain only requested days and preserve successful batches on network errors. Reuse results within the import or report. Leave FIRE's month-end series unchanged.
- [ ] Rerun the same tests. Expect both sides at published precision and zero requests for empty input.
- [ ] Commit the provider and tests together.

### Task 2. Calculate IRPF from USD transactions

**Files:** Create `irpf_usd.py`. Modify `scripts.py`, `tests/test_irpf_portfolio.py` and `tests/test_scripts.py`. Trace existing calculations in `models/managers/write.py` before changing their report callers.

**Interface:** `build_usd_report(*, user_pk: int, year: int) -> UsdReport`. Return the two year-end cost calculations by asset ID, sale proceeds and realized results by asset ID and month, and missing quotes by asset, date and side. Task 1 supplies the quotes.

- [ ] Add `test_usd_report_uses_historical_quotes_for_closed_positions`. Buy 10 units at USD 10, sell 4 then 6 at USD 12, all stored at 5.59. Mock purchase PTAX 5.10 and both sale quotes 5.30. Put the two sales in different months and assert their combined proceeds. Assert `proceeds == Decimal("636")`, `partial_gain == Decimal("50.40")`, `final_gain == Decimal("75.60")`. Include a subsequent repurchase and ensure the earlier basis has cleared.
- [ ] Extend the existing bonus and repurchase cases. Check both displayed cost methods, prior-year acquisitions, manual and imported rows, two users, BRL and USD in the same report, fractional shares and missing purchase or sale quotes. Snapshot transactions and closed-operation rows before and after reporting.
- [ ] Run `uv run pytest variable_income_assets/tests/test_irpf_portfolio.py variable_income_assets/tests/test_scripts.py -q`. Confirm a mismatch with the stored-rate calculation.
- [ ] Load the user's USD trades through year-end once, ordered by asset, date and ID. Include positions fully sold in the report year. Apply [question 21][faq] as above. Use `irpf_price` for buys and declared bonuses. Track both the existing comparison method and the remaining proportional cost method in memory. For each sale, deduct its share of remaining cost, keep that sale's result and reset the position at zero quantity.
- [ ] Pass the report from `print_irpf_infos` into `_print_assets_portfolio` and both taxable and exempt US stock and crypto sections. For USD, replace stored-rate inputs from `annotate_irpf_infos`, `_get_irpf_acquisition_costs`, `historic()`, `_get_closed_roi` and `_get_partial_sell_roi` in report output. Keep the existing aggregation signs, type filters and BRL paths. Avoid reading today's exchange rate for historical USD amounts.
- [ ] Flag missing quotes by symbol, date and side. Print unaffected holdings and results. Mark affected aggregates incomplete and never treat a missing amount as zero. Keep historical calculations read-only.
- [ ] Rerun the task tests plus `uv run pytest variable_income_assets/tests/test_queries.py -q`. Expect correct totals, unchanged snapshots and no live BCB requests.
- [ ] Commit the report and regression tests together.

### Task 3. Parse the Inter confirmation

**Files:** Create `integrations/inter/__init__.py`, `integrations/inter/parser.py`, `integrations/inter/schemas.py`, `tests/integrations/test__inter_parser.py` and a synthetic `tests/integrations/fixtures/inter_trades.pdf`. Update `django/pyproject.toml`, `django/uv.lock` and both `django/requirements-*.txt` exports.

**Interface:** `parse_confirmation(pdf: bytes) -> list[Trade]` using the shared frozen record from `integrations/trades/schemas.py`. Raise `InterParserError` for a bad file, with page context when available.

- [ ] Write `test_seven_fills_cross_pages` against the [worked example](../specs/2026-12-29-inter-usd-trade-import-design.md#worked-example). Assert `len(fills) == 7`, CHTR quantities 7 and 0.35123642, three URA buys and two NXE buys including 0.13881644. Check the 23 December trade date, positive sell quantities and unit prices 176.841, 30.5886 and 7.4386. Move the fractional sell to the next page in a fixture variation and repeat the assertions.
- [ ] Run `uv run pytest variable_income_assets/tests/integrations/test__inter_parser.py -q`. Confirm the new reader is missing.
- [ ] Add `pypdf` using `uv add pypdf`. Regenerate both requirements exports with the exact `uv export` commands in their headers. Check the diff for unrelated dependency changes.
- [ ] Use each page’s column headings to locate the trade cells. Validate the document, pages and trade fields with Pydantic. Ignore fees, totals and disclosures. Reject unrelated, unreadable, empty and truncated confirmations without returning partial trades.
- [ ] Rerun the parser tests, including malformed documents. Expect seven independent fills and safe error messages.
- [ ] Commit the parser, dependency files and synthetic fixtures together.

### Task 4. Share trade processing between brokers

**Files:** Create `integrations/trades/schemas.py`, `integrations/trades/handlers.py` and `tests/integrations/test__trades.py`. Use independent Pydantic models for B3 and Inter rows. Both extend the shared trade record and use the same writer. Keep position-based asset creation in B3.

**Interface:** Use `apply_trades(*, user, trades, assets, missing_reason, create_asset=None, rates=None)`. B3 supplies the position-based asset creation callback. Inter supplies the USD asset map and exchange rates. Each `TradeRate` carries an optional decimal value and its source or an explanation of the missing quote.

- [ ] Pin the existing behavior in tests. Two fresh identical fills yield two creations. A key already present before a run yields no action. Two fills for one missing ticker yield `["skipped"]`. An oversell followed by a valid trade yields `["error", "transaction_created"]`.
- [ ] Run `uv run pytest variable_income_assets/tests/integrations/test__b3_handlers.py -k negociac -q` to establish the B3 baseline. Add a failing USD case with an identically named BRL asset and a different user's USD holding.
- [ ] Extract the existing grouping and write loop. Keep B3's first match by ID, existing-key set, chronological ordering, per-fill savepoints and serializer. For Inter restrict matches to the user's USD assets and omit the asset creation callback. Return one **Ignorado** for a missing symbol without offering a B3 workbook. Leave position-based creation unchanged for B3.
- [ ] Pass typed trade data to DRF’s `ImportedTransactionSerializer`. Supply the quote only for USD trades. Add string fields `current_currency_conversion_rate` and `rate_source` to the Inter transaction details. Retain the normal serializer error path for rejected trades. A sale's write result never gates a purchase.
- [ ] Run `uv run pytest variable_income_assets/tests/integrations/test__b3_handlers.py variable_income_assets/tests/integrations/test__b3_import_api.py variable_income_assets/tests/integrations/test__trades.py -q`. Expect all B3 and shared-handler cases to pass.
- [ ] Commit the shared path with its regression tests.

### Task 5. Calculate portfolio rates from the confirmation

**Files:** Create `integrations/inter/rates.py` and `tests/integrations/test__inter_rates.py`.

**Interface:** `daily_portfolio_rates(*, assets: dict[str, Asset], fills: list[Trade]) -> Iterator[tuple[list[Trade], TradeRates]]`. Key by symbol, trade date and action. Consume tasks 1, 3 and 4.

- [ ] Write `test_only_pdf_sales_fund_purchases`. With CHTR at 5.59, assert all seven example rates equal `Decimal("5.59")`, including the USD 139.91 excess. Remove the sale from the PDF while keeping it in the database and assert purchases use that day's PTAX. Include a matching saved sale still in the PDF and verify it contributes once.
- [ ] Write `test_sales_weighted_by_gross_usd`. USD 600 at 5.20 and USD 400 at 5.60 give `Decimal("5.36")` on purchases. Each sale retains its own rate. Reverse the fill order and repeat. Cover sell-only dates, partial sales, full closure, reopening, a same-symbol repurchase and a later trade that must not change a backdated result.
- [ ] Run `uv run pytest variable_income_assets/tests/integrations/test__inter_rates.py -q` and confirm the missing calculator.
- [ ] Resolve the same USD assets as task 4. Replay the user's relevant holdings by date and ID with portfolio `price` and stored rates. Reduce remaining BRL and USD costs proportionally on a partial sale and clear both on closure. For each trade date take the opening ratio of BRL cost to USD cost. Apply each group through the shared writer before reading the next date’s opening position. This includes saved matches once and excludes failed writes.
- [ ] Calculate the day's purchase rate from PDF sales with known opening rates before saving any fill. Weight by positive `quantity × price`. For purchase-only dates use task 1's buy quote. Quantize once when providing the serializer's two-decimal value. Identify sources by ticker, weighted tickers or PTAX date. Report an unavailable purchase quote as a row error with its date. Keep this separate from a missing symbol, which B3 skips.
- [ ] Rerun the task tests with mocked quotes. Confirm the seven-fill case needs no quote request and that a missing PTAX date leaves other dates usable.
- [ ] Commit the rate calculation and tests.

### Task 6. Expose preview and apply

**Files:** Create `integrations/inter/import_service.py` and `tests/integrations/test__inter_import_api.py`. Modify `serializers.py` and `views.py`.

**Interface:** `run_inter_import(*, user_id: int, file: UploadedFile, dry_run: bool, rate_overrides: dict[int, TradeRate] | None = None) -> dict`. Multipart `POST assets/inter_import` takes one `file`, a required `dry_run` and optional `rate_overrides` as a JSON array. Return the B3 result shape with `reports.negociacoes.actions`.

- [x] Validate manual rates with DRF and apply each rate to one PDF execution by `fill_id`. Test identical executions, partial fills, missing PTAX, retries, preview rollback and independent historical IRPF rates.
- [ ] Build the authenticated API tests from `tests/integrations/test__b3_import_api.py`. With the clock after the example trade date, assert seven creation actions on preview, no persisted changes, seven saved fills on apply and no creations on retry. Verify asset balances, read models, closed operations and the rate saved for each transaction.
- [ ] Cover multiple uploads under the same key, unreadable PDFs, a missing symbol, a rejected sale with a known rate, a saved match between preview and apply and an unexpected failure after the first write. Assert HTTP 400 for file errors, row outcomes for domain errors and complete rollback for the unexpected failure.
- [ ] Run `uv run pytest variable_income_assets/tests/integrations/test__inter_import_api.py -q` and confirm the missing action.
- [ ] Add a sibling to `b3_import` using its authentication, multipart parsers, result serializer and file error format. Use DRF’s `InterImportSerializer` to require one upload and one explicit preview or apply flag before reading. Pass only the authenticated user's ID. Parse, calculate rates and call task 4 under B3's transaction pattern. Roll back preview, rerun against current state on apply and return the resulting actions.
- [ ] Rerun the task tests and `uv run pytest variable_income_assets/tests/integrations -k 'b3 or inter_' -q`. Verify no duplicate creation or leaked preview writes.
- [ ] Commit the endpoint and tests.

### Task 7. Add Inter Securities to the Ativos import menu

**Files:** Create `Import/ImportButton.tsx`, `ImportInter/index.tsx` and `Import/TradeImportDialog.test.tsx`. Modify `Table/TopToolbar/index.tsx`, `api/index.ts`, `Import/FileDropArea.tsx`, `Import/types.ts` and `Import/ImportReport.tsx`. Follow `ImportB3/index.tsx` for dialog state and cache invalidation.

**Interface:** `importInter(formData: FormData): Promise<ImportResponse>` and `InterImportDrawer({ open, onClose }: { open: boolean; onClose: () => void })`. Use task 6's response.

- [x] Place a rate input in each transaction row of the Inter preview table. Refresh the preview after edits, allow restoring defaults and clear edits when returning to file selection.
- [ ] In Vitest and jsdom, test single-file selection and drop, rejection of multiple PDFs, network errors, pending buttons, **Voltar**, replacement, preview and apply. Assert `formData.get("dry_run")` equals `"true"` then `"false"`. Only apply refreshes assets, transactions, reports and indicators.
- [ ] Run `yarn vitest run src/pages/private/Assets/Import/TradeImportDialog.test.tsx` and confirm the missing component.
- [ ] Use one **Importar** split button with B3 as the default. Include **Inter Securities · Renda variável EUA** in its dropdown for USD buys and sells. Pass `accept=".pdf"` and `multiple={false}` to the shared drop area, defaulting to multiple for B3. Follow the two-step dialog and use the existing report. Add optional transaction detail fields from task 4. Show USD price, rate and source only when supplied. Keep B3 formatting and the **Ignorado** and **Erro** labels.
- [ ] Repeat the component test, run `yarn tsx src/pages/private/Assets/ImportB3/logic.test.ts` and `yarn tsc --noEmit`. Expect passing tests and no new type errors.
- [ ] Commit the UI and tests together.

## Final verification

- [ ] From `django/`, run `uv run pytest variable_income_assets/tests variable_income_assets/integrations/b3/tests -q` with mocked PTAX and a local test database. Verify no live quotes or customer data were used.
- [ ] Check `git diff --check` and the complete change list for unrelated files, migrations, customer identifiers and unintended changes to B3. Record test results and any unresolved behavior before handoff.

[law]: https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2023/lei/l14754.htm
[faq]: https://www.gov.br/fazenda/pt-br/acesso-a-informacao/perguntas-frequentes/tributacao-offshore/perguntas-e-respostas-offshores-in-rfb-2-180-22-05-24.pdf#page=15
[settlement]: https://www.gov.br/fazenda/pt-br/acesso-a-informacao/perguntas-frequentes/tributacao-offshore/perguntas-e-respostas-offshores-in-rfb-2-180-22-05-24.pdf#page=16
[bcb]: https://dadosabertos.bcb.gov.br/dataset/dolar-americano-usd-todos-os-boletins-diarios
