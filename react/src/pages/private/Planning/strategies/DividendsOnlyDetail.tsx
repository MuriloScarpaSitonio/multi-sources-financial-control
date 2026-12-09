import { useLayoutEffect, useMemo, useState } from "react";

import Stack from "@mui/material/Stack";

import DividendsOnlyIndicator from "../../Home/DividendsOnlyIndicator";
import { useAssetsIndicators } from "../../Assets/Indicators/hooks";
import { useBankAccountsSummary } from "../../Expenses/hooks";
import { useDividendMonthlyAverage } from "../../Incomes/Indicators/hooks";
import {
  getDividendsOnlyPlanningPreferences,
  type PlanningPreferences,
} from "../api";
import {
  usePlanningPreferences,
  useSelectedMethod,
  useUpdatePlanningPreferences,
} from "../hooks";
import StrategyHeader from "../StrategyHeader";
import { STRATEGY_CONTENT } from "../strategyContent";
import { useStrategyCommonData } from "../useStrategyCommonData";

const METHOD = "dividends_only" as const;

const DividendsOnlyDetail = () => {
  const content = STRATEGY_CONTENT[METHOD];
  const { selectedMethod } = useSelectedMethod();
  const isActive = selectedMethod === METHOD;

  const { data: planningData } = usePlanningPreferences();
  const preferences = planningData?.preferences;
  const dividendsOnlyPreferences = getDividendsOnlyPlanningPreferences(preferences);
  const { mutate: updatePreferences, isPending: isUpdating } =
    useUpdatePlanningPreferences();

  // Draft state — initialized from saved prefs, re-synced on refetch (post-save
  // reconciles, refetches from other surfaces overwrite local edits).
  const [patrimonyOverride, setPatrimonyOverride] = useState<number | null>(
    dividendsOnlyPreferences.simulated_patrimony,
  );
  const [yieldOverride, setYieldOverride] = useState<number | null>(
    dividendsOnlyPreferences.yield_override,
  );
  const [savingsOverride, setSavingsOverride] = useState<number | null>(
    dividendsOnlyPreferences.monthly_savings_override,
  );
  const [expensesOverride, setExpensesOverride] = useState<number | null>(
    dividendsOnlyPreferences.monthly_expenses_override,
  );
  const [windowYears, setWindowYears] = useState(
    dividendsOnlyPreferences.history_window_years,
  );

  useLayoutEffect(() => {
    setPatrimonyOverride(dividendsOnlyPreferences.simulated_patrimony);
    setYieldOverride(dividendsOnlyPreferences.yield_override);
    setSavingsOverride(dividendsOnlyPreferences.monthly_savings_override);
    setExpensesOverride(dividendsOnlyPreferences.monthly_expenses_override);
    setWindowYears(dividendsOnlyPreferences.history_window_years);
  }, [
    dividendsOnlyPreferences.simulated_patrimony,
    dividendsOnlyPreferences.history_window_years,
    dividendsOnlyPreferences.monthly_expenses_override,
    dividendsOnlyPreferences.monthly_savings_override,
    dividendsOnlyPreferences.yield_override,
  ]);

  const { avgExpenses, isLoading: isCommonLoading } = useStrategyCommonData();
  const { data: assetsIndicators, isPending: isAssetsLoading } = useAssetsIndicators({
    includeYield: true,
  });
  const { data: { total: bankAmount } = { total: 0 }, isPending: isBankLoading } =
    useBankAccountsSummary();
  const {
    data: avgPassiveIncome = 0,
    isPending: isIncomesLoading,
  } = useDividendMonthlyAverage();

  const patrimonyTotal = (assetsIndicators?.total ?? 0) + bankAmount;
  const isDataLoading =
    isAssetsLoading || isBankLoading || isCommonLoading || isIncomesLoading;

  const isDirty = useMemo(
    () =>
      !!planningData &&
      (patrimonyOverride !== dividendsOnlyPreferences.simulated_patrimony ||
        yieldOverride !== dividendsOnlyPreferences.yield_override ||
        savingsOverride !== dividendsOnlyPreferences.monthly_savings_override ||
        expensesOverride !== dividendsOnlyPreferences.monthly_expenses_override ||
        windowYears !== dividendsOnlyPreferences.history_window_years),
    [
      planningData,
      dividendsOnlyPreferences.simulated_patrimony,
      patrimonyOverride,
      dividendsOnlyPreferences.history_window_years,
      windowYears,
      dividendsOnlyPreferences.monthly_expenses_override,
      dividendsOnlyPreferences.monthly_savings_override,
      dividendsOnlyPreferences.yield_override,
      yieldOverride,
      savingsOverride,
      expensesOverride,
    ],
  );

  const handleSelect = () => updatePreferences({ selected_method: METHOD });

  const handleSave = () => {
    const patch: PlanningPreferences = {
      dividends_only: {
        simulated_patrimony: patrimonyOverride,
        yield_override: yieldOverride,
        monthly_savings_override: savingsOverride,
        monthly_expenses_override: expensesOverride,
        history_window_years: windowYears,
      },
    };
    updatePreferences(patch);
  };

  return (
    <Stack spacing={3} pb={3}>
      <StrategyHeader
        title={content.title}
        subtitle={content.subtitle}
        isActive={isActive}
        isMutating={isUpdating}
        onSelect={handleSelect}
        isDirty={isDirty}
        onSave={handleSave}
      />

      <DividendsOnlyIndicator
        avgPassiveIncome={avgPassiveIncome}
        avgExpenses={avgExpenses}
        patrimonyTotal={patrimonyTotal}
        isLoading={isDataLoading}
        isPersisting={isUpdating}
        simulatedPatrimony={patrimonyOverride}
        onSimulatedPatrimonyChange={setPatrimonyOverride}
        simulatedYield={yieldOverride}
        onSimulatedYieldChange={setYieldOverride}
        simulatedSavings={savingsOverride}
        onSimulatedSavingsChange={setSavingsOverride}
        simulatedExpenses={expensesOverride}
        onSimulatedExpensesChange={setExpensesOverride}
        windowYears={windowYears}
        onWindowYearsChange={setWindowYears}
      />
    </Stack>
  );
};

export default DividendsOnlyDetail;
