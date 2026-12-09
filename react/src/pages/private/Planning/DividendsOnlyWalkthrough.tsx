import { Fragment, useState, type ReactNode } from "react";
import Box from "@mui/material/Box";
import Stack from "@mui/material/Stack";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import {
  Colors,
  FontSizes,
  FontWeights,
  getColor,
  Text,
} from "../../../design-system";
import { useHideValues } from "../../../hooks/useHideValues";
import { formatCurrency } from "../utils";
import {
  balanceAtMonth,
  dividendGoal,
  dividendIncome,
  formatMonthsAsDuration,
  type DividendScenario,
} from "./dividendSimulation";
import {
  ChartTooltipBox,
  compactNumberTick,
  GoalProgressBar,
} from "./shared/simulationResultParts";
import StrategyExplanationPanels from "./shared/StrategyExplanationPanels";
import WalkthroughFrame from "./shared/WalkthroughFrame";
import { STRATEGY_CONTENT } from "./strategyContent";

const STEPS = ["Patrimônio necessário", "Tempo até a meta"];
const CHART_POINTS = 48;

const Note = ({ children }: { children: ReactNode }) => (
  <Text size={FontSizes.EXTRA_SMALL} color={Colors.neutral400}>
    {children}
  </Text>
);

// Tiles joined by operators, the last one being the result.
const Equation = ({
  terms,
}: {
  terms: readonly { label: string; value: string; operator?: string }[];
}) => (
  <Stack direction="row" alignItems="center" gap={1} flexWrap="wrap">
    {terms.map(({ label, value, operator }, index) => {
      const isResult = index === terms.length - 1;
      return (
        <Fragment key={label}>
          {operator && (
            <Text size={FontSizes.SMALL} color={Colors.neutral400}>
              {operator}
            </Text>
          )}
          <Stack
            sx={{
              px: 1.5,
              py: 1,
              borderRadius: 1,
              border: "1px solid",
              borderColor: getColor(
                isResult ? Colors.brand : Colors.neutral400,
              ),
            }}
          >
            <Text size={FontSizes.EXTRA_SMALL} color={Colors.neutral400}>
              {label}
            </Text>
            <Text
              size={FontSizes.SMALL}
              weight={FontWeights.SEMI_BOLD}
              color={isResult ? Colors.brand : undefined}
            >
              {value}
            </Text>
          </Stack>
        </Fragment>
      );
    })}
  </Stack>
);

const BarEnds = ({ left, right }: { left: string; right: string }) => (
  <Stack direction="row" justifyContent="space-between" gap={2}>
    <Note>{left}</Note>
    <Note>{right}</Note>
  </Stack>
);

const Steps = ({ scenario }: { scenario: DividendScenario }) => {
  const [step, setStep] = useState(0);
  const { hideValues } = useHideValues();
  const money = (value: number) => (hideValues ? "***" : formatCurrency(value));
  const { patrimony, annualYield, monthlySavings, expenses } = scenario;
  const yieldLabel = `${annualYield.toLocaleString("pt-BR", { maximumFractionDigits: 2 })}%`;
  const { target, months } = dividendGoal(scenario);
  const reached = months <= 0;
  const horizon = Math.max(12, Math.ceil(months * 1.25));
  const path =
    step === 1 && isFinite(months) && !reached
      ? Array.from({ length: CHART_POINTS + 1 }, (_, index) => {
          const month = (index * horizon) / CHART_POINTS;
          return {
            year: month / 12,
            income: dividendIncome(balanceAtMonth(scenario, month), annualYield),
          };
        })
      : null;

  return (
    <WalkthroughFrame
      idPrefix="dividends-only"
      title="Como calculamos a meta de proventos"
      description="Os 2 passos mostram como seu cenário é usado para calcular a meta e o tempo até ela."
      steps={STEPS}
      activeStep={step}
      onStepChange={setStep}
    >
      <Stack gap={1.5}>
        {step === 0 && (
          <>
            <Note>
              A meta é o patrimônio em que a renda de proventos, no mesmo
              yield, iguala as despesas.
            </Note>
            <Equation
              terms={[
                { label: "Despesas mensais", value: money(expenses) },
                { label: "Meses", value: "12", operator: "×" },
                { label: "Yield anual", value: yieldLabel, operator: "÷" },
                { label: "Meta", value: money(target), operator: "=" },
              ]}
            />
            <Stack gap={0.5}>
              <GoalProgressBar
                progress={(patrimony / target) * 100}
                goalLabel="meta de patrimônio"
                tooltip="Patrimônio atual dividido pelo patrimônio necessário."
                hideValues={hideValues}
              />
              <BarEnds
                left={`Hoje ${money(patrimony)}`}
                right={`Meta ${money(target)}`}
              />
            </Stack>
            <Text
              size={FontSizes.EXTRA_SMALL}
              color={reached ? Colors.brand : Colors.danger200}
            >
              {reached
                ? "Seu patrimônio já atinge a meta."
                : `Faltam ${money(target - patrimony)}`}
            </Text>
          </>
        )}
        {step === 1 && (
          <>
            <Note>
              A cada mês, os proventos são reinvestidos e o aporte de{" "}
              {money(monthlySavings)} é somado ao patrimônio. A meta é atingida
              quando a renda mensal alcança as despesas.
            </Note>
            {path && (
              <ResponsiveContainer width="100%" height={220}>
                <LineChart
                  data={path}
                  margin={{ top: 10, right: 10, left: 5, bottom: 20 }}
                >
                  <CartesianGrid vertical={false} strokeDasharray="5" />
                  <XAxis
                    dataKey="year"
                    type="number"
                    domain={[0, horizon / 12]}
                    tickFormatter={(value) => Number(value).toFixed(0)}
                    stroke={getColor(Colors.neutral0)}
                    tickLine={false}
                    label={{
                      value: "Anos a partir de hoje",
                      position: "insideBottom",
                      offset: -10,
                      fill: getColor(Colors.neutral400),
                      fontSize: 11,
                    }}
                  />
                  <YAxis
                    tickFormatter={(value) =>
                      hideValues ? "***" : compactNumberTick(value)
                    }
                    stroke={getColor(Colors.brand400)}
                    tickLine={false}
                    axisLine={false}
                  />
                  <Tooltip
                    content={({ active, payload, label }) =>
                      !active || !payload?.length ? null : (
                        <ChartTooltipBox>
                          <p>Ano {Number(label).toFixed(1)}</p>
                          <p>Renda: {money(Number(payload[0].value))}/mês</p>
                        </ChartTooltipBox>
                      )
                    }
                  />
                  <ReferenceLine
                    y={expenses}
                    stroke={getColor(Colors.danger200)}
                    strokeDasharray="5 5"
                    label={{
                      value: "Despesas",
                      position: "insideBottomRight",
                      fill: getColor(Colors.danger200),
                      fontSize: 11,
                    }}
                  />
                  <ReferenceLine
                    x={months / 12}
                    stroke={getColor(Colors.neutral400)}
                    strokeDasharray="5 5"
                    label={{
                      value: "Meta",
                      position: "insideTopLeft",
                      fill: getColor(Colors.neutral400),
                      fontSize: 11,
                    }}
                  />
                  <Line
                    type="monotone"
                    dataKey="income"
                    name="Renda mensal"
                    stroke={getColor(Colors.brand)}
                    dot={false}
                    strokeWidth={2}
                    isAnimationActive={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            )}
            <Text size={FontSizes.EXTRA_SMALL} color={Colors.neutral400}>
              <em>
                Resultado deste cenário:{" "}
                <Box
                  component="span"
                  sx={{
                    color: getColor(
                      isFinite(months) ? Colors.brand : Colors.danger200,
                    ),
                  }}
                >
                  {reached
                    ? "meta já atingida"
                    : isFinite(months)
                      ? `meta em ${formatMonthsAsDuration(months)}`
                      : "sem patrimônio e sem aporte, a meta não é alcançada"}
                </Box>
              </em>
            </Text>
            <Note>
              O cálculo assume yield constante e preços estáveis em termos
              reais. É uma estimativa conservadora, não uma previsão.
            </Note>
          </>
        )}
      </Stack>
    </WalkthroughFrame>
  );
};

export default function DividendsOnlyWalkthrough({
  scenario,
}: {
  scenario: DividendScenario;
}) {
  return (
    <StrategyExplanationPanels
      walkthrough={
        scenario.annualYield > 0 && scenario.expenses > 0 ? (
          <Steps scenario={scenario} />
        ) : null
      }
      about={STRATEGY_CONTENT.dividends_only.rationale}
    />
  );
}
