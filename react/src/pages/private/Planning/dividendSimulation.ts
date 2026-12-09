export type DividendScenario = {
  patrimony: number;
  annualYield: number;
  monthlySavings: number;
  expenses: number;
};

export function dividendIncome(patrimony: number, annualYield: number) {
  return patrimony * (annualYield / 1200);
}

// Each month starts with the previous balance; dividends are reinvested and
// the contribution arrives at month end, just as in the headline time-to-goal.
export function balanceAtMonth(scenario: DividendScenario, month: number) {
  const { patrimony, annualYield, monthlySavings } = scenario;
  const rate = annualYield / 1200;
  if (rate === 0) return patrimony + month * monthlySavings;
  const growth = Math.expm1(month * Math.log1p(rate));
  return patrimony + growth * (patrimony + monthlySavings / rate);
}

export function dividendGoal(scenario: DividendScenario) {
  const { patrimony, annualYield, monthlySavings, expenses } = scenario;
  const rate = annualYield / 1200;
  const target = rate > 0 ? expenses / rate : 0;
  if (expenses <= 0 || rate <= 0) return { target, months: Infinity };
  if (patrimony >= target) return { target, months: 0 };
  const monthlyGrowth = patrimony * rate + monthlySavings;
  const months =
    monthlyGrowth > 0
      ? Math.log1p(((target - patrimony) * rate) / monthlyGrowth) /
        Math.log1p(rate)
      : Infinity;
  return { target, months };
}

// Format months as "~Xa Ym" or "~Xa" or "~Ym".
export const formatMonthsAsDuration = (months: number): string => {
  if (!isFinite(months)) return "nunca";
  if (months <= 0) return "agora";
  if (months < 12) {
    const m = Math.max(1, Math.ceil(months));
    return `~${m} ${m === 1 ? "mês" : "meses"}`;
  }
  const years = Math.floor(months / 12);
  const rem = Math.round(months - years * 12);
  if (rem === 0) return `~${years} ano${years === 1 ? "" : "s"}`;
  return `~${years}a ${rem}m`;
};
