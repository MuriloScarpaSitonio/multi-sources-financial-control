import { expect, it } from "vitest";
import {
  balanceAtMonth,
  dividendGoal,
  dividendIncome,
} from "./dividendSimulation";

const scenario = {
  patrimony: 200000,
  annualYield: 6,
  monthlySavings: 500,
  expenses: 1500,
};

it("reaches the displayed target when projected income covers expenses", () => {
  const goal = dividendGoal(scenario);
  expect(goal.target).toBeCloseTo(300000);
  expect(dividendIncome(scenario.patrimony, scenario.annualYield)).toBeCloseTo(
    1000,
  );
  expect(balanceAtMonth(scenario, goal.months)).toBeCloseTo(goal.target);
  const first = Math.ceil(goal.months);
  expect(dividendIncome(balanceAtMonth(scenario, first - 1), 6)).toBeLessThan(
    scenario.expenses,
  );
  expect(
    dividendIncome(balanceAtMonth(scenario, first), 6),
  ).toBeGreaterThanOrEqual(scenario.expenses);
});

it("reinvests the opening balance's dividend before the monthly contribution", () => {
  const plan = {
    patrimony: 1000,
    annualYield: 12,
    expenses: 13,
    monthlySavings: 100,
  };
  expect(balanceAtMonth(plan, 0)).toBe(1000);
  expect(balanceAtMonth(plan, 1)).toBeCloseTo(1110);
  expect(balanceAtMonth(plan, 3)).toBeCloseTo(1333.311);
  expect(Math.ceil(dividendGoal(plan).months)).toBe(3);
});

it("handles an already covered expense, no contributions, and an unreachable target", () => {
  expect(dividendGoal({ ...scenario, expenses: 1000 }).months).toBe(0);
  const dividendsOnly = { ...scenario, monthlySavings: 0 };
  expect(
    balanceAtMonth(dividendsOnly, dividendGoal(dividendsOnly).months),
  ).toBeCloseTo(300000);
  expect(dividendGoal({ ...dividendsOnly, patrimony: 0 }).months).toBe(
    Infinity,
  );
  expect(dividendGoal({ ...scenario, annualYield: 0 }).months).toBe(Infinity);
  expect(balanceAtMonth({ ...scenario, annualYield: 0 }, 12)).toBe(206000);
});
