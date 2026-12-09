import { useMemo, useState } from "react";

import Box from "@mui/material/Box";
import Paper from "@mui/material/Paper";
import Skeleton from "@mui/material/Skeleton";
import Stack from "@mui/material/Stack";
import Tooltip from "@mui/material/Tooltip";
import LinearProgress, { linearProgressClasses } from "@mui/material/LinearProgress";
import { styled } from "@mui/material/styles";

import {
  Colors,
  FontSizes,
  FontWeights,
  getColor,
  Text,
} from "../../../design-system";
import { useHideValues } from "../../../hooks/useHideValues";
import { formatCurrency } from "../utils";
import { BarChartCreditedAndProvisionedWithAvg } from "../Incomes/Reports/charts";
import { useIncomesHistoric } from "../Incomes/Reports/hooks";
import { useHomeRevenuesIndicators } from "../Revenues/hooks/useRevenuesIndicators";
import FireScenarioNumberInput from "../Planning/fire/FireScenarioNumberInput";
import {
  dividendGoal,
  dividendIncome,
  formatMonthsAsDuration,
} from "../Planning/dividendSimulation";
import DividendsOnlyWalkthrough from "../Planning/DividendsOnlyWalkthrough";
import ScenarioPanel from "../Planning/shared/ScenarioPanel";
import { GoalProgressBar } from "../Planning/shared/simulationResultParts";
import { DEFAULT_DIVIDENDS_ONLY_PREFERENCES } from "../Planning/api";
import SimulationStudioShell, {
  useStudioLayout,
} from "../Planning/shared/SimulationStudioShell";
import {
  TYPICAL_DIVIDEND_YIELD,
  TYPICAL_TRAILING_IPCA_PCT,
} from "./consts";
import { MetricBlock } from "./FireSimulationResults";

const DEFAULT_WINDOW_YEARS =
  DEFAULT_DIVIDENDS_ONLY_PREFERENCES.history_window_years;

const formatMonthsAsCompactDuration = (months: number): string => {
  if (!isFinite(months)) return "nunca";
  if (months <= 0) return "agora";
  if (months < 12) {
    const m = Math.max(1, Math.ceil(months));
    return `~${m}m`;
  }
  const years = Math.floor(months / 12);
  const rem = Math.round(months - years * 12);
  if (rem === 0) return `~${years}a`;
  return `~${years}a ${rem}m`;
};

const ProgressBar = styled(LinearProgress)(({ value }) => ({
  height: 24,
  borderRadius: 10,
  [`&.${linearProgressClasses.colorPrimary}`]: {
    backgroundColor: getColor(Colors.neutral600),
  },
  [`& .${linearProgressClasses.bar}`]: {
    borderRadius: 10,
    backgroundColor:
      value && value >= 100 ? getColor(Colors.brand) : getColor(Colors.danger200),
  },
}));

type DividendsOnlyIndicatorProps = {
  avgPassiveIncome: number;
  avgExpenses: number;
  patrimonyTotal: number;
  isLoading: boolean;
  compact?: boolean;
  hideLabel?: boolean;
  isPersisting?: boolean;
  simulatedPatrimony?: number | null;
  onSimulatedPatrimonyChange?: (value: number | null) => void;
  simulatedYield?: number | null;
  onSimulatedYieldChange?: (value: number | null) => void;
  simulatedSavings?: number | null;
  onSimulatedSavingsChange?: (value: number | null) => void;
  simulatedExpenses?: number | null;
  onSimulatedExpensesChange?: (value: number | null) => void;
  windowYears?: number;
  onWindowYearsChange?: (value: number) => void;
};

const DividendsOnlyIndicator = ({
  avgPassiveIncome,
  avgExpenses,
  patrimonyTotal,
  isLoading,
  compact = false,
  hideLabel = false,
  isPersisting = false,
  simulatedPatrimony: controlledSimulatedPatrimony,
  onSimulatedPatrimonyChange,
  simulatedYield: controlledSimulatedYield,
  onSimulatedYieldChange,
  simulatedSavings: controlledSimulatedSavings,
  onSimulatedSavingsChange,
  simulatedExpenses: controlledSimulatedExpenses,
  onSimulatedExpensesChange,
  windowYears: controlledWindowYears,
  onWindowYearsChange,
}: DividendsOnlyIndicatorProps) => {
  const { hideValues } = useHideValues();
  const layout = useStudioLayout();
  const currentYield = patrimonyTotal > 0 ? (avgPassiveIncome * 12 / patrimonyTotal) * 100 : 6;
  const [localSimulatedYield, setLocalSimulatedYield] = useState<number | null>(null);
  const [localSimulatedPatrimony, setLocalSimulatedPatrimony] = useState<number | null>(null);
  const [localSimulatedSavings, setLocalSimulatedSavings] = useState<number | null>(null);
  const [localSimulatedExpenses, setLocalSimulatedExpenses] = useState<number | null>(null);
  const [localWindowYears, setLocalWindowYears] = useState(DEFAULT_WINDOW_YEARS);
  const simulatedPatrimony =
    controlledSimulatedPatrimony !== undefined
      ? controlledSimulatedPatrimony
      : localSimulatedPatrimony;
  const simulatedYield =
    controlledSimulatedYield !== undefined
      ? controlledSimulatedYield
      : localSimulatedYield;
  const simulatedSavings =
    controlledSimulatedSavings !== undefined
      ? controlledSimulatedSavings
      : localSimulatedSavings;
  const simulatedExpenses =
    controlledSimulatedExpenses !== undefined
      ? controlledSimulatedExpenses
      : localSimulatedExpenses;
  const setSimulatedPatrimony = (value: number | null) => {
    if (onSimulatedPatrimonyChange) onSimulatedPatrimonyChange(value);
    else setLocalSimulatedPatrimony(value);
  };
  const setSimulatedYield = (value: number | null) => {
    if (onSimulatedYieldChange) onSimulatedYieldChange(value);
    else setLocalSimulatedYield(value);
  };
  const setSimulatedSavings = (value: number | null) => {
    if (onSimulatedSavingsChange) onSimulatedSavingsChange(value);
    else setLocalSimulatedSavings(value);
  };
  const setSimulatedExpenses = (value: number | null) => {
    if (onSimulatedExpensesChange) onSimulatedExpensesChange(value);
    else setLocalSimulatedExpenses(value);
  };
  const setWindowYears = (value: number) => {
    if (onWindowYearsChange) onWindowYearsChange(value);
    else setLocalWindowYears(value);
  };
  // The panel edits the draft; results keep the last recalculated scenario.
  const draft = {
    yield: simulatedYield,
    patrimony: simulatedPatrimony,
    savings: simulatedSavings,
    expenses: simulatedExpenses,
    windowYears: controlledWindowYears ?? localWindowYears,
  };
  const [applied, setApplied] = useState<typeof draft | null>(null);
  const shown = applied ?? draft;
  const canRecalculate =
    applied !== null &&
    (Object.keys(draft) as (keyof typeof draft)[]).some(
      (key) => draft[key] !== applied[key],
    );
  const edit =
    <T,>(set: (value: T) => void) =>
    (value: T) => {
      setApplied((current) => current ?? draft);
      set(value);
    };
  const windowYears = shown.windowYears;
  const effectiveYield = shown.yield ?? currentYield;
  const effectivePatrimony = shown.patrimony ?? patrimonyTotal;
  // Forward-looking only: coverage %, required patrimony, time-to-goal use this.
  // Historical diagnostics (Pior trimestre, Cobertura média, YoY) intentionally stay anchored
  // to the real avgExpenses so they don't shift counterfactually with the slider.
  const effectiveExpenses = shown.expenses ?? avgExpenses;

  const { data: revenuesIndicators } = useHomeRevenuesIndicators();
  const avgRevenues = revenuesIndicators?.avg ?? 0;
  const defaultSavings = Math.max(0, avgRevenues - avgExpenses);
  const monthlySavings = shown.savings ?? defaultSavings;

  const simulatedMonthlyIncome = dividendIncome(effectivePatrimony, effectiveYield);
  const usesYieldEstimate = shown.patrimony !== null || shown.yield !== null;
  const displayIncome = usesYieldEstimate
    ? simulatedMonthlyIncome
    : avgPassiveIncome;
  const coveragePercentage =
    effectiveExpenses > 0 ? (displayIncome / effectiveExpenses) * 100 : 0;

  // Historical passive income, window controlled by the user (windowYears).
  const { historyStartDate, historyEndDate } = useMemo(() => {
    const now = new Date();
    const months = windowYears * 12;
    const start = new Date(now.getFullYear(), now.getMonth() - (months - 1), 1);
    const end = new Date(now.getFullYear(), now.getMonth() + 1, 0);
    return { historyStartDate: start, historyEndDate: end };
  }, [windowYears]);

  const { data: historicData, isPending: isHistoricLoading } = useIncomesHistoric({
    startDate: historyStartDate,
    endDate: historyEndDate,
    aggregatePeriod: "month",
  });

  const history = historicData?.historic ?? [];

  const monthsAboveExpenses = useMemo(
    () =>
      avgExpenses > 0
        ? history.filter((h) => h.credited >= avgExpenses).length
        : 0,
    [history, avgExpenses],
  );

  // Diagnostics on the actual history window. Sorted ascending by date so
  // rolling-window and YoY comparisons are chronological. API returns
  // "DD/MM/YYYY"; we reorder to "YYYYMMDD" via split/reverse for lex sort.
  const diagnostics = useMemo(() => {
    if (history.length === 0 || avgExpenses <= 0) return null;

    const sorted = [...history].sort((a, b) => {
      const ka = (a.month ?? "").split("/").reverse().join("");
      const kb = (b.month ?? "").split("/").reverse().join("");
      return ka.localeCompare(kb);
    });

    const coverages = sorted.map((h) => (h.credited / avgExpenses) * 100);
    const meanCoverage =
      coverages.reduce((s, c) => s + c, 0) / coverages.length;
    const variance =
      coverages.reduce((s, c) => s + (c - meanCoverage) ** 2, 0) /
      coverages.length;
    const stdevCoverage = Math.sqrt(variance);

    let worstQuarterCoverage: number | null = null;
    if (sorted.length >= 3) {
      let minSum = Infinity;
      for (let i = 0; i <= sorted.length - 3; i++) {
        const sum =
          sorted[i].credited + sorted[i + 1].credited + sorted[i + 2].credited;
        if (sum < minSum) minSum = sum;
      }
      worstQuarterCoverage = (minSum / (3 * avgExpenses)) * 100;
    }

    let yoyDeltaPct: number | null = null;
    // Need at least one full prior year (12m) plus some recent months to compare.
    // Use the most recent 12m vs the 12m before that (require >=6m of prior).
    if (sorted.length >= 18) {
      const recent = sorted.slice(-12);
      const priorEnd = sorted.length - 12;
      const priorStart = Math.max(0, priorEnd - 12);
      const prior = sorted.slice(priorStart, priorEnd);
      if (prior.length >= 6) {
        const recentAvg =
          recent.reduce((s, h) => s + h.credited, 0) / recent.length;
        const priorAvg =
          prior.reduce((s, h) => s + h.credited, 0) / prior.length;
        if (priorAvg > 0) {
          yoyDeltaPct = ((recentAvg - priorAvg) / priorAvg) * 100;
        }
      }
    }

    const yoyRealDeltaPct =
      yoyDeltaPct !== null
        ? ((1 + yoyDeltaPct / 100) / (1 + TYPICAL_TRAILING_IPCA_PCT / 100) - 1) * 100
        : null;

    return {
      meanCoverage,
      stdevCoverage,
      worstQuarterCoverage,
      yoyDeltaPct,
      yoyRealDeltaPct,
    };
  }, [history, avgExpenses]);

  if (isLoading) {
    return <Skeleton height={48} sx={{ borderRadius: "10px" }} />;
  }

  const money = (value: number) => (hideValues ? "***" : formatCurrency(value));
  const tooltipTitle = `Os proventos mensais do cenário (${money(displayIncome)}) são divididos pelas despesas mensais (${money(effectiveExpenses)}). A meta de 100% indica cobertura na média.`;

  const scenario = {
    patrimony: effectivePatrimony,
    annualYield: effectiveYield,
    monthlySavings,
    expenses: effectiveExpenses,
  };
  const goal = dividendGoal(scenario);
  const { target: requiredPatrimony, months: monthsToGoal } = goal;
  const hasGoal = effectiveYield > 0 && effectiveExpenses > 0;
  const monthlyGap = displayIncome - effectiveExpenses;

  const results = (
    <Stack gap={0.5}>
      {compact ? (
        <>
          <Tooltip title={tooltipTitle} arrow placement="top">
            <div style={{ position: "relative" }}>
              <ProgressBar
                variant="determinate"
                value={Math.min(coveragePercentage, 100)}
              />
              <Stack
                direction="row"
                justifyContent="space-between"
                alignItems="center"
                sx={{
                  position: "absolute",
                  top: "50%",
                  left: 0,
                  right: 0,
                  transform: "translateY(-50%)",
                  px: 1.5,
                  textShadow: "0 1px 2px rgba(0, 0, 0, 0.6)",
                }}
              >
                {!hideLabel && (
                  <Text
                    color={Colors.neutral0}
                    weight={FontWeights.MEDIUM}
                    size={FontSizes.SEMI_SMALL}
                  >
                    Viver de proventos
                  </Text>
                )}
                {hideValues ? (
                  <Skeleton
                    sx={{
                      bgcolor: getColor(Colors.neutral300),
                      width: "60px",
                    }}
                    animation={false}
                  />
                ) : (
                  <Text
                    color={Colors.neutral0}
                    weight={FontWeights.SEMI_BOLD}
                    size={FontSizes.SEMI_SMALL}
                  >
                    {coveragePercentage.toFixed(1)}%
                  </Text>
                )}
              </Stack>
            </div>
          </Tooltip>
          <Text size={FontSizes.EXTRA_SMALL} color={Colors.neutral400}>
            Meta: {money(requiredPatrimony)}
            {coveragePercentage < 100 && monthlySavings > 0
              ? ` (${formatMonthsAsCompactDuration(monthsToGoal)} no ritmo atual)`
              : ""}
          </Text>
        </>
      ) : (
        <Stack gap={1.25} mb={1}>
          <Text size={FontSizes.SMALL} weight={FontWeights.SEMI_BOLD}>
            Resultado da simulação
          </Text>
          <Box
            sx={{
              display: "grid",
              gap: 1.25,
              gridTemplateColumns: {
                xs: "1fr",
                sm: "repeat(3, minmax(0, 1fr))",
              },
            }}
          >
            <MetricBlock
              label="Patrimônio atual"
              value={money(effectivePatrimony)}
              hideValues={hideValues}
            >
              <GoalProgressBar
                progress={coveragePercentage}
                goalLabel="meta de proventos"
                hideValues={hideValues}
                tooltip={tooltipTitle}
              />
            </MetricBlock>
            <MetricBlock
              label="Meta de proventos"
              value={hasGoal ? money(requiredPatrimony) : "—"}
              sub={
                !hasGoal
                  ? undefined
                  : coveragePercentage >= 100
                    ? "Meta atingida"
                    : `Faltam ${money(Math.max(requiredPatrimony - effectivePatrimony, 0))}`
              }
              hideValues={hideValues}
            />
            <MetricBlock
              label="Quando a renda cobre as despesas?"
              value={
                !hasGoal
                  ? "—"
                  : coveragePercentage >= 100
                    ? "Hoje"
                    : isFinite(monthsToGoal)
                      ? formatMonthsAsDuration(monthsToGoal)
                      : "Meta não alcançada"
              }
              sub="No ritmo de aporte atual"
              tone={hasGoal && !isFinite(monthsToGoal) ? "bad" : "good"}
            />
            <MetricBlock
              label="Renda de proventos"
              value={`${money(displayIncome)}/mês`}
              sub={`Yield ${effectiveYield.toLocaleString("pt-BR", { maximumFractionDigits: 1 })}%`}
              hideValues={hideValues}
            />
            <MetricBlock
              label="Despesas"
              value={`${money(effectiveExpenses)}/mês`}
              hideValues={hideValues}
            />
            <MetricBlock
              label="Folga mensal"
              value={`${monthlyGap >= 0 ? "Sobram" : "Faltam"} ${money(Math.abs(monthlyGap))}/mês`}
              sub="Renda menos despesas"
              tone={monthlyGap < 0 ? "bad" : "good"}
              hideValues={hideValues}
            />
          </Box>
        </Stack>
      )}
      {!compact && (
        <Text size={FontSizes.EXTRA_SMALL} color={Colors.neutral400}>
          Faixa típica para carteiras focadas em dividendos:{" "}
          {TYPICAL_DIVIDEND_YIELD.rangeMin}%–{TYPICAL_DIVIDEND_YIELD.rangeMax}%
          {" "}(IDIV ~{TYPICAL_DIVIDEND_YIELD.idiv}%, IFIX ~{TYPICAL_DIVIDEND_YIELD.ifix}%)
        </Text>
      )}
      {!compact && (
        <Stack gap={0.5} mt={1}>
          {history.length > 0 && avgExpenses > 0 && (
            <Stack
              direction="row"
              alignItems="baseline"
              gap={3}
              flexWrap="wrap"
            >
              <Stack direction="row" alignItems="baseline" gap={1}>
                <Text size={FontSizes.LARGE} weight={FontWeights.SEMI_BOLD} color={Colors.brand}>
                  {((monthsAboveExpenses / history.length) * 100).toFixed(0)}%
                </Text>
                <Text size={FontSizes.EXTRA_SMALL} color={Colors.neutral400}>
                  dos últimos {windowYears} {windowYears === 1 ? "ano" : "anos"} cobriram as despesas
                </Text>
              </Stack>
              {diagnostics && (
                <>
                  <Tooltip
                    title="Para cada mês: cobertura = proventos / despesas × 100. Mostra a média e o desvio padrão (raiz da média dos quadrados dos desvios em relação à média). Cerca de 2/3 dos meses ficam dentro da faixa média ± desvio."
                    arrow
                    placement="top"
                  >
                    <Stack direction="row" alignItems="baseline" gap={0.5}>
                      <Text size={FontSizes.EXTRA_SMALL} color={Colors.neutral400}>
                        Cobertura média
                      </Text>
                      <Text size={FontSizes.SMALL} weight={FontWeights.MEDIUM}>
                        {hideValues
                          ? "***"
                          : `${diagnostics.meanCoverage.toFixed(0)}% (± ${diagnostics.stdevCoverage.toFixed(0)}%)`}
                      </Text>
                    </Stack>
                  </Tooltip>
                  {diagnostics.worstQuarterCoverage !== null && (
                    <Tooltip
                      title="Pior janela de 3 meses consecutivos: total de proventos recebidos dividido por 3× a média mensal de despesas. Análogo a 'sequence-of-returns risk'."
                      arrow
                      placement="top"
                    >
                      <Stack direction="row" alignItems="baseline" gap={0.5}>
                        <Text size={FontSizes.EXTRA_SMALL} color={Colors.neutral400}>
                          Pior trimestre
                        </Text>
                        <Text
                          size={FontSizes.SMALL}
                          weight={FontWeights.MEDIUM}
                          color={
                            diagnostics.worstQuarterCoverage >= 100
                              ? Colors.brand
                              : Colors.danger200
                          }
                        >
                          {hideValues
                            ? "***"
                            : `${diagnostics.worstQuarterCoverage.toFixed(0)}%`}
                        </Text>
                      </Stack>
                    </Tooltip>
                  )}
                  {diagnostics.yoyDeltaPct !== null && (
                    <Tooltip
                      title="Variação % entre a média mensal de proventos dos últimos 12 meses e dos 12 meses anteriores. Mostra se sua renda passiva está crescendo ou encolhendo ano a ano."
                      arrow
                      placement="top"
                    >
                      <Stack direction="row" alignItems="baseline" gap={0.5}>
                        <Text size={FontSizes.EXTRA_SMALL} color={Colors.neutral400}>
                          Tendência YoY
                        </Text>
                        <Text
                          size={FontSizes.SMALL}
                          weight={FontWeights.MEDIUM}
                          color={
                            diagnostics.yoyDeltaPct >= 0
                              ? Colors.brand
                              : Colors.danger200
                          }
                        >
                          {hideValues
                            ? "***"
                            : `${diagnostics.yoyDeltaPct >= 0 ? "+" : ""}${diagnostics.yoyDeltaPct.toFixed(0)}%`}
                        </Text>
                      </Stack>
                    </Tooltip>
                  )}
                  {diagnostics.yoyRealDeltaPct !== null && (
                    <Tooltip
                      title={`YoY descontando inflação. Calculado como (1 + YoY nominal) ÷ (1 + IPCA) − 1, com IPCA de referência de ${TYPICAL_TRAILING_IPCA_PCT}% a.a. (revisado anualmente). Negativo significa que seus proventos estão perdendo poder de compra real.`}
                      arrow
                      placement="top"
                    >
                      <Stack direction="row" alignItems="baseline" gap={0.5}>
                        <Text size={FontSizes.EXTRA_SMALL} color={Colors.neutral400}>
                          YoY real
                        </Text>
                        <Text
                          size={FontSizes.SMALL}
                          weight={FontWeights.MEDIUM}
                          color={
                            diagnostics.yoyRealDeltaPct >= 0
                              ? Colors.brand
                              : Colors.danger200
                          }
                        >
                          {hideValues
                            ? "***"
                            : `${diagnostics.yoyRealDeltaPct >= 0 ? "+" : ""}${diagnostics.yoyRealDeltaPct.toFixed(0)}%`}
                        </Text>
                      </Stack>
                    </Tooltip>
                  )}
                </>
              )}
            </Stack>
          )}
          {isHistoricLoading ? (
            <Skeleton height={240} sx={{ borderRadius: "10px" }} />
          ) : history.length === 0 ? (
            <Text size={FontSizes.EXTRA_SMALL} color={Colors.neutral400}>
              Sem histórico de proventos para exibir.
            </Text>
          ) : (
            <BarChartCreditedAndProvisionedWithAvg
              data={history}
              avg={avgExpenses}
              aggregatePeriod="month"
              chartType="bar"
              responsive
              height={240}
              referenceLabel="Despesas"
              referenceStroke={getColor(Colors.danger200)}
              showLegend={false}
              creditedFill={getColor(Colors.brand400)}
              hideProvisioned
            />
          )}
        </Stack>
      )}
    </Stack>
  );

  if (compact) return results;

  return (
    <SimulationStudioShell
      layout={layout}
      testId="dividends-only-studio"
      keepPanelMounted
      renderPanel={(onCollapse) => (
        <ScenarioPanel
          patrimony={{
            value: draft.patrimony ?? patrimonyTotal,
            isOverridden: draft.patrimony !== null,
            onChange: edit(setSimulatedPatrimony),
          }}
          expenses={{
            value: draft.expenses ?? avgExpenses,
            isOverridden: draft.expenses !== null,
            onChange: edit(setSimulatedExpenses),
          }}
          monthlySavings={{
            value: draft.savings ?? defaultSavings,
            isOverridden: draft.savings !== null,
            onChange: edit(setSimulatedSavings),
          }}
          fields={
            <FireScenarioNumberInput
              label="Yield anual"
              value={draft.yield ?? currentYield}
              min={1}
              max={15}
              step={0.5}
              decimalScale={2}
              suffix="% a.a."
              disabled={isPersisting}
              onChange={edit(setSimulatedYield)}
              onReset={
                draft.yield !== null
                  ? () => edit(setSimulatedYield)(null)
                  : undefined
              }
            />
          }
          advanced={
            <FireScenarioNumberInput
              label="Janela do histórico"
              tooltip="Período usado nos indicadores históricos e no gráfico de proventos."
              value={draft.windowYears}
              min={1}
              max={10}
              step={1}
              decimalScale={0}
              suffix=" anos"
              disabled={isPersisting}
              onChange={edit(setWindowYears)}
              onReset={
                draft.windowYears !== DEFAULT_WINDOW_YEARS
                  ? () => edit(setWindowYears)(DEFAULT_WINDOW_YEARS)
                  : undefined
              }
            />
          }
          canRecalculate={canRecalculate}
          isCalculating={false}
          onRecalculate={() => setApplied(null)}
          isPersisting={isPersisting}
          onCollapse={onCollapse}
        />
      )}
      explanation={<DividendsOnlyWalkthrough scenario={scenario} />}
      results={
        <Paper
          elevation={1}
          sx={{ p: { xs: 2, md: 3 }, minWidth: 0, borderRadius: 2 }}
        >
          {results}
        </Paper>
      }
    />
  );
};

export default DividendsOnlyIndicator;
