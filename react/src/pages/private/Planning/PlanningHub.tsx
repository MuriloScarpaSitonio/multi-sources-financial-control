import { useMemo } from "react";

import Chip from "@mui/material/Chip";
import Paper from "@mui/material/Paper";
import Skeleton from "@mui/material/Skeleton";
import Stack from "@mui/material/Stack";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import { Link } from "react-router-dom";

import {
  Colors,
  FontSizes,
  FontWeights,
  getColor,
  Text,
} from "../../../design-system";
import { useAssetsIndicators } from "../Assets/Indicators/hooks";
import { useAssetsReports } from "../Assets/Reports/AssetAggregationReports/hooks";
import { GroupBy, Kinds } from "../Assets/Reports/types";
import { useBankAccountsSummary } from "../Expenses/hooks";
import { useHomeExpensesIndicators } from "../Expenses/Indicators/hooks";
import { useDividendMonthlyAverage } from "../Incomes/Indicators/hooks";
import { useHomeRevenuesIndicators } from "../Revenues/hooks/useRevenuesIndicators";
import DividendsOnlyIndicator from "../Home/DividendsOnlyIndicator";
import ConstantDollarIndicator from "../Home/ConstantDollarIndicator";
import { buildPortfolio } from "../Home/firePortfolio";
import OneOverNIndicator from "../Home/OneOverNIndicator";
import VPWIndicator from "../Home/VPWIndicator";
import { usePlanningPreferences } from "./hooks";
import { useSelectedMethod } from "./hooks";
import {
  getDividendsOnlyPlanningPreferences,
  getFirePlanningPreferences,
  getOneOverNPlanningPreferences,
  getVPWPlanningPreferences,
  type ActiveMethodKey,
} from "./api";
import { STRATEGY_CONTENT } from "./strategyContent";
import { useFireAllocation } from "./fireAllocation";

const STRATEGY_ORDER: ActiveMethodKey[] = [
  "fire",
  "dividends_only",
  "one_over_n",
  "vpw",
];

const PlanningHub = () => {
  const { selectedMethod } = useSelectedMethod();
  const {
    data: planningData,
    isError: isPlanningError,
    isPending: isPlanningLoading,
  } = usePlanningPreferences();
  const preferences = planningData?.preferences;
  const firePreferences = getFirePlanningPreferences(preferences);
  const dividendsOnlyPreferences =
    getDividendsOnlyPlanningPreferences(preferences);
  const oneOverNPreferences = getOneOverNPlanningPreferences(preferences);
  const vpwPreferences = getVPWPlanningPreferences(preferences);
  const dateOfBirth = planningData?.dateOfBirth ?? null;
  const {
    data: fireAllocationData,
    isPending: isFireAllocationLoading,
    isError: isFireAllocationError,
  } = useFireAllocation();
  const firePortfolio = useMemo(
    () => buildPortfolio(fireAllocationData?.buckets ?? [], firePreferences),
    [fireAllocationData?.buckets, firePreferences],
  );

  const { data: assetsIndicators, isPending: isAssetsLoading } =
    useAssetsIndicators({ includeYield: true });
  const {
    data: { total: bankAmount } = { total: 0 },
    isPending: isBankLoading,
  } = useBankAccountsSummary();
  const {
    data: expensesIndicators,
    isPending: isExpensesLoading,
    isError: isExpensesError,
  } = useHomeExpensesIndicators({ includeFireAvg: true });
  const {
    data: avgPassiveIncome = 0,
    isPending: isIncomesLoading,
  } = useDividendMonthlyAverage();
  const {
    data: revenuesIndicators,
    isPending: isRevenuesLoading,
    isError: isRevenuesError,
  } = useHomeRevenuesIndicators();
  const { isPending: isReportsLoading } = useAssetsReports({
    kind: Kinds.TOTAL_INVESTED,
    group_by: GroupBy.TYPE,
    current: true,
    percentage: false,
  });

  const patrimonyTotal = (assetsIndicators?.total ?? 0) + bankAmount;
  const avgExpenses = expensesIndicators?.fire_avg ?? 0;
  const avgMonthlySavings =
    (revenuesIndicators?.avg ?? 0) - (expensesIndicators?.avg ?? 0);
  const isDataLoading =
    isAssetsLoading || isBankLoading || isExpensesLoading || isRevenuesLoading;

  const compactIndicators: Record<ActiveMethodKey, React.ReactNode> = {
    fire: (
      <ConstantDollarIndicator
        patrimonyTotal={patrimonyTotal}
        avgExpenses={avgExpenses}
        isLoading={isDataLoading || isReportsLoading || isFireAllocationLoading}
        withdrawalRate={firePreferences.withdrawal_rate}
        targetYears={firePreferences.target_years}
        portfolio={firePortfolio}
        samplingMethod={firePreferences.sampling_method}
        simulatedExpenses={firePreferences.monthly_expenses_override}
        compact
        hideLabel
      />
    ),
    dividends_only: (
      <DividendsOnlyIndicator
        avgPassiveIncome={avgPassiveIncome}
        avgExpenses={avgExpenses}
        patrimonyTotal={patrimonyTotal}
        isLoading={isDataLoading || isIncomesLoading}
        simulatedYield={dividendsOnlyPreferences.yield_override}
        simulatedSavings={dividendsOnlyPreferences.monthly_savings_override}
        simulatedExpenses={dividendsOnlyPreferences.monthly_expenses_override}
        compact
        hideLabel
      />
    ),
    one_over_n: (
      <OneOverNIndicator
        allocation={fireAllocationData?.buckets ?? []}
        preferences={oneOverNPreferences}
        avgExpenses={avgExpenses}
        avgMonthlySavings={avgMonthlySavings}
        isLoading={
          isPlanningLoading ||
          isExpensesLoading ||
          isRevenuesLoading ||
          isFireAllocationLoading
        }
        isError={
          isPlanningError ||
          isFireAllocationError ||
          isExpensesError ||
          isRevenuesError ||
          (!isPlanningLoading && !planningData) ||
          (!isFireAllocationLoading &&
            !Array.isArray(fireAllocationData?.buckets)) ||
          (!isExpensesLoading &&
            ![expensesIndicators?.avg, expensesIndicators?.fire_avg].every(
              (v) => typeof v === "number" && Number.isFinite(v),
            )) ||
          (!isRevenuesLoading && !Number.isFinite(revenuesIndicators?.avg))
        }
        dateOfBirth={dateOfBirth}
        compact
        hideLabel
      />
    ),
    vpw: (
      <VPWIndicator
        isError={isPlanningError || isFireAllocationError || isExpensesError}
        allocation={fireAllocationData?.buckets ?? []}
        preferences={vpwPreferences}
        avgExpenses={avgExpenses}
        isLoading={isDataLoading || isFireAllocationLoading}
        dateOfBirth={dateOfBirth}
        compact
        hideLabel
      />
    ),
  };

  return (
    <Stack spacing={3} pb={3}>
      <Text weight={FontWeights.SEMI_BOLD}>Estratégias</Text>
      {STRATEGY_ORDER.map((key) => {
        const content = STRATEGY_CONTENT[key];
        const isActive = selectedMethod === key;

        return (
          <Link
            key={key}
            to={`/planning/${key}`}
            style={{ textDecoration: "none" }}
          >
            <Paper
              elevation={isActive ? 3 : 1}
              sx={{
                p: 3,
                borderRadius: 2,
                borderLeft: `4px solid ${isActive ? getColor(Colors.brand) : "transparent"}`,
                cursor: "pointer",
                transition: "box-shadow 0.2s",
                "&:hover": { boxShadow: 4 },
              }}
            >
              <Stack gap={2}>
                <Stack
                  direction="row"
                  justifyContent="space-between"
                  alignItems="center"
                >
                  <Stack gap={0.5}>
                    <Text
                      weight={FontWeights.SEMI_BOLD}
                      size={FontSizes.MEDIUM}
                    >
                      {content.title}
                    </Text>
                    <Text size={FontSizes.SMALL} color={Colors.neutral400}>
                      {content.subtitle}
                    </Text>
                  </Stack>
                  {isActive && (
                    <Chip
                      icon={<CheckCircleIcon />}
                      label="Estratégia ativa"
                      color="success"
                      size="small"
                    />
                  )}
                </Stack>
                {compactIndicators[key]}
              </Stack>
            </Paper>
          </Link>
        );
      })}
    </Stack>
  );
};

export default PlanningHub;
