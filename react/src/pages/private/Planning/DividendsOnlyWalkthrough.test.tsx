import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";

import DividendsOnlyWalkthrough from "./DividendsOnlyWalkthrough";

vi.stubGlobal(
  "ResizeObserver",
  class {
    observe() {}
    unobserve() {}
    disconnect() {}
  },
);
afterEach(cleanup);

const scenario = {
  patrimony: 200000,
  annualYield: 6,
  monthlySavings: 500,
  expenses: 1500,
};

it("walks through income, target and time to goal with the scenario numbers", async () => {
  render(<DividendsOnlyWalkthrough scenario={scenario} />);
  await userEvent.click(
    screen.getByRole("button", { name: "Como funciona a simulação" }),
  );
  expect(screen.getByText(/Faltam R\$\s?100\.000/)).toBeVisible();
  await userEvent.click(screen.getByText("Tempo até a meta"));
  expect(screen.getByText(/meta em ~\d+a/)).toBeVisible();
});

it("asks for a valid scenario when yield is zero", async () => {
  render(
    <DividendsOnlyWalkthrough scenario={{ ...scenario, annualYield: 0 }} />,
  );
  await userEvent.click(
    screen.getByRole("button", { name: "Como funciona a simulação" }),
  );
  expect(screen.getByText(/Preencha um cenário válido/)).toBeVisible();
});
