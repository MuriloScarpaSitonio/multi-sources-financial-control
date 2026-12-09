import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ThemeProvider, createTheme } from "@mui/material/styles";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import DividendsOnlyDetail from "./DividendsOnlyDetail";
import OneOverNDetail from "./OneOverNDetail";

const state = vi.hoisted(() => ({ mutate: vi.fn(), history: [] as { month: string; credited: number; provisioned: number }[] }));
vi.mock("../hooks", () => ({
  useSelectedMethod: () => ({ selectedMethod: "fire" }),
  usePlanningPreferences: () => ({
    data: {
      preferences: {
        selected_method: "fire",
        dividends_only: { yield_override: 6 },
        one_over_n: { target_depletion_age: 95 },
      },
      dateOfBirth: "1986-01-01",
    },
  }),
  useUpdatePlanningPreferences: () => ({
    mutate: state.mutate,
    isPending: false,
  }),
}));
vi.mock("../useStrategyCommonData", () => ({
  useStrategyCommonData: () => ({
    avgExpenses: 5000,
    derivedMonthlySavings: 1000,
    isLoading: false,
    hasRequiredData: true,
    isError: false,
    retry: vi.fn(),
  }),
}));
vi.mock("../fireAllocation", () => ({
  useFireAllocation: () => ({
    data: { buckets: [{ category: "CASH", series: "CASH", total: 1000000 }] },
    isPending: false,
    isError: false,
    refetch: vi.fn(),
  }),
}));
vi.mock("../../Assets/Indicators/hooks", () => ({
  useAssetsIndicators: () => ({ data: { total: 1000000 }, isPending: false }),
}));
vi.mock("../../Expenses/hooks", () => ({
  useBankAccountsSummary: () => ({ data: { total: 0 }, isPending: false }),
}));
vi.mock("../../Incomes/Indicators/hooks", () => ({
  useDividendMonthlyAverage: () => ({ data: 4000, isPending: false }),
}));
vi.mock("../../Incomes/Reports/hooks", () => ({
  useIncomesHistoric: () => ({ data: { historic: state.history }, isPending: false }),
}));
vi.mock("../../Revenues/hooks/useRevenuesIndicators", () => ({
  useHomeRevenuesIndicators: () => ({ data: { avg: 6000 }, isPending: false }),
}));

afterEach(() => {
  cleanup();
  state.mutate.mockReset();
  state.history = [];
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("keeps the dividend results visible when the scenario sidebar is collapsed", async () => {
  const user = userEvent.setup();
  render(
    <MemoryRouter>
      <ThemeProvider theme={createTheme()}>
        <DividendsOnlyDetail />
      </ThemeProvider>
    </MemoryRouter>,
  );

  const scenario = screen.getByRole("complementary", { name: "Seu cenário" });
  const panel = within(scenario);
  expect(panel.getAllByRole("textbox")).toEqual(
["Patrimônio", "Despesas mensais", "Aportes mensais", "Yield anual"].map((name) =>
      panel.getByRole("textbox", { name }),
    ),
  );
  const recalculate = panel.getByRole("button", { name: "Recalcular" });
  expect(recalculate).toBeDisabled();
  await user.click(panel.getByRole("button", { name: "Aumentar Despesas mensais" }));
  expect(screen.getByText("100%")).toBeVisible();
  await user.click(recalculate);
  expect(screen.getByText("91%")).toBeVisible();
  expect(screen.getByText(/Sem histórico de proventos/)).toBeVisible();

  await user.click(
    within(scenario).getByRole("button", { name: "Recolher cenário" }),
  );
  expect(screen.queryByRole("textbox", { name: "Despesas mensais" })).toBeNull();
  expect(screen.getByText(/Sem histórico de proventos/)).toBeVisible();

  await user.click(screen.getByRole("button", { name: "Expandir cenário" }));
  expect(panel.getByRole("textbox", { name: "Despesas mensais" })).toHaveValue("R$ 5.500");
  await user.click(panel.getByRole("button", { name: "Resetar Despesas mensais" }));
  await user.click(panel.getByRole("button", { name: "Recalcular" }));
  await user.click(panel.getByRole("button", { name: "Premissas avançadas" }));
  await user.click(panel.getByRole("button", { name: "Aumentar Janela do histórico" }));
  await user.click(panel.getByRole("button", { name: "Recalcular" }));
  await user.click(screen.getByRole("button", { name: "Salvar alterações" }));
  expect(state.mutate).toHaveBeenCalledWith({
    dividends_only: expect.objectContaining({ history_window_years: 4 }),
  });
  expect(screen.getByText("100%")).toBeVisible();
});

it("shows the walkthrough and strategy description", async () => {
  const user = userEvent.setup();
  render(
    <MemoryRouter>
      <ThemeProvider theme={createTheme()}>
        <DividendsOnlyDetail />
      </ThemeProvider>
    </MemoryRouter>,
  );

  const explanation = screen.getByRole("button", { name: "Como funciona a simulação" });
  expect(explanation).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByText("Como calculamos a meta de proventos")).toBeNull();
  await user.click(explanation);
  expect(screen.getByText("Como calculamos a meta de proventos")).toBeVisible();
  await user.click(explanation);
  expect(explanation).toHaveAttribute("aria-expanded", "false");
  const about = screen.getByRole("button", { name: "Sobre a estratégia" });
  await user.click(about);
  expect(screen.getByText(/sem vender ativos/)).toBeVisible();
});

it.each([
  {
    strategy: "dividends_only",
    Component: DividendsOnlyDetail,
    changed: { yield_override: 6.5 },
  },
  {
    strategy: "one_over_n",
    Component: OneOverNDetail,
    changed: { target_depletion_age: 96 },
  },
])(
  "saves inactive $strategy separately from activation",
  async ({ strategy, Component, changed }) => {
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    );
    vi.stubGlobal(
      "Worker",
      class {
        postMessage() {}
        terminate() {}
      },
    );
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <ThemeProvider theme={createTheme()}>
          <Component />
        </ThemeProvider>
      </MemoryRouter>,
    );
    expect(
      screen.queryByRole("button", { name: "Salvar alterações" }),
    ).toBeNull();
    if (strategy === "one_over_n") {
      await user.click(
        screen.getByRole("button", { name: "Aumentar Idade alvo" }),
      );
    } else {
      await user.click(screen.getByRole("button", { name: "Aumentar Yield anual" }));
    }
    await user.click(
      screen.getByRole("button", { name: "Aumentar Patrimônio" }),
    );
    await user.click(
      await screen.findByRole("button", { name: "Salvar alterações" }),
    );
    expect(state.mutate).toHaveBeenCalledTimes(1);
    expect(state.mutate).toHaveBeenCalledWith({
      [strategy]: expect.objectContaining({
        ...changed,
        simulated_patrimony: expect.any(Number),
      }),
    });
    await user.click(
      screen.getByRole("button", { name: "Selecionar como ativa" }),
    );
    expect(state.mutate).toHaveBeenLastCalledWith({
      selected_method: strategy,
    });
  },
);
