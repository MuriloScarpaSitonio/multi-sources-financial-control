import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import B3ImportDrawer from "../ImportB3";
import { importB3, importInter } from "../api";
import InterImportDrawer from "../ImportInter";
import ImportButton from "./ImportButton";

const { reports, indicators, snack } = vi.hoisted(() => ({
  reports: vi.fn(),
  indicators: vi.fn(),
  snack: vi.fn(),
}));
vi.mock("../api", () => ({ importB3: vi.fn(), importInter: vi.fn() }));
vi.mock("../Indicators/hooks", () => ({
  useInvalidateAssetsIndicatorsQueries: () => ({ invalidate: indicators }),
}));
vi.mock("../Reports/hooks", () => ({
  useInvalidateAssetsReportsQueries: () => ({ invalidate: reports }),
}));
vi.mock("notistack", async () => ({
  ...(await vi.importActual<typeof import("notistack")>("notistack")),
  enqueueSnackbar: snack,
}));
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function setup() {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(
    <QueryClientProvider client={client}>
      <InterImportDrawer open onClose={vi.fn()} />
    </QueryClientProvider>,
  );
  return { invalidate };
}
const pdf = (name: string) =>
  new File(["%PDF-"], name, { type: "application/pdf" });
const input = () =>
  document.querySelector('input[type="file"]') as HTMLInputElement;
const button = (name: string) => screen.getByRole("button", { name });
const preview = {
  dry_run: true,
  reports: {
    negociacoes: {
      dry_run: true,
      actions: [
        {
          action: "transaction_created",
          code: "URA",
          transaction: {
            fill_id: 3,
            action: "BUY",
            price: "30.5886",
            quantity: "20",
            operation_date: "2026-12-23",
            current_currency_conversion_rate: "5.59",
            rate_source: "CHTR",
          },
        },
      ],
    },
  },
};
function setupImportButton() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ImportButton />
    </QueryClientProvider>,
  );
}

it("opens the B3 workbook importer directly from Importar", async () => {
  setupImportButton();
  fireEvent.click(button("Importar"));
  expect(await screen.findByText("Importar arquivos da B3")).toBeVisible();
  expect(input().accept).toBe(".xlsx");
  expect(input().multiple).toBe(true);
});

it("offers Inter Securities trades in the dropdown and keeps B3 as the default", async () => {
  setupImportButton();
  fireEvent.click(button("Escolher origem da importação"));
  const menu = await screen.findByRole("menu");
  expect(within(menu).getByRole("menuitem", { name: /B3/ })).toBeVisible();
  const inter = within(menu).getByRole("menuitem", {
    name: /Inter Securities.*Renda variável EUA/,
  });
  expect(inter).toHaveTextContent("Compras e vendas em USD");
  fireEvent.click(inter);
  expect(
    await screen.findByText(
      "Importar renda variável dos EUA · Inter Securities",
    ),
  ).toBeVisible();
  expect(input().accept).toBe(".pdf");
  expect(input().multiple).toBe(false);
  fireEvent.click(button("Cancelar"));
  fireEvent.click(await screen.findByRole("button", { name: "Importar" }));
  expect(await screen.findByText("Importar arquivos da B3")).toBeVisible();
  expect(input().accept).toBe(".xlsx");
});

it("previews one file and applies only the reviewed replacement", async () => {
  const { invalidate } = setup();
  const submit = vi.mocked(importInter);
  submit
    .mockResolvedValueOnce(preview)
    .mockResolvedValueOnce(preview)
    .mockResolvedValueOnce({ dry_run: false, reports: {} });
  expect(input().multiple).toBe(false);
  expect(button("Pré-visualizar")).toBeDisabled();
  fireEvent.change(input(), { target: { files: [pdf("a.pdf")] } });
  fireEvent.click(button("Pré-visualizar"));
  fireEvent.click(await screen.findByRole("button", { name: "Voltar" }));
  const replacement = pdf("replacement.pdf");
  fireEvent.drop(input().parentElement!, {
    dataTransfer: { files: [replacement] },
  });
  fireEvent.click(button("Pré-visualizar"));
  const rate = await screen.findByRole("textbox", { name: /URA.*Compra/ });
  expect(rate.closest("tr")).toHaveTextContent("Compra 20 @ US$ 30.5886");
  expect(rate.closest("tr")).not.toHaveTextContent("CHTR");
  expect(rate.closest(".MuiInput-root")).toBeInTheDocument();
  expect(
    within(rate.closest("td")!).getByText(
      "Cotação do dólar no dia da transação",
    ),
  ).toBeVisible();
  expect(rate).toHaveAccessibleName(
    /^Cotação do dólar no dia da transação · URA/,
  );
  const info = within(rate.closest("td")!).getByTestId("InfoOutlinedIcon");
  fireEvent.mouseOver(info);
  expect(await screen.findByRole("tooltip")).toHaveTextContent(
    "Origem da cotação: CHTR",
  );
  fireEvent.mouseLeave(info);
  expect(rate).toHaveValue("R$ 5,59");
  const apply = await screen.findByRole("button", { name: "Aplicar" });
  expect(invalidate).not.toHaveBeenCalled();
  expect(reports).not.toHaveBeenCalled();
  fireEvent.click(apply);
  await waitFor(() => expect(invalidate).toHaveBeenCalledTimes(2));
  expect(reports).toHaveBeenCalledOnce();
  expect(indicators).toHaveBeenCalledOnce();
  expect(submit.mock.calls.map(([fd]) => fd.get("dry_run"))).toEqual([
    "true",
    "true",
    "false",
  ]);
  expect(submit.mock.calls[2][0].get("file")).toBe(replacement);
});
it("rejects multiple files and allows retry after a failed preview", async () => {
  setup();
  fireEvent.drop(input().parentElement!, {
    dataTransfer: { files: [pdf("1.pdf"), pdf("2.pdf")] },
  });
  expect(screen.getByRole("alert")).toHaveTextContent("um único PDF");
  expect(button("Pré-visualizar")).toBeDisabled();
  let reject!: (error: Error) => void;
  vi.mocked(importInter).mockImplementationOnce(
    () =>
      new Promise((_, fail) => {
        reject = fail;
      }),
  );
  fireEvent.change(input(), { target: { files: [pdf("one.pdf")] } });
  const run = button("Pré-visualizar");
  fireEvent.click(run);
  await waitFor(() => expect(run).toBeDisabled());
  reject(new Error("offline"));
  await waitFor(() =>
    expect(snack).toHaveBeenCalledWith(expect.stringContaining("Inter"), {
      variant: "error",
    }),
  );
  expect(button("Pré-visualizar")).toBeEnabled();
});

it("keeps B3 workbook selection and its existing multipart fields", async () => {
  vi.mocked(importB3).mockResolvedValueOnce(preview);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <B3ImportDrawer open onClose={vi.fn()} />
    </QueryClientProvider>,
  );
  expect(input().multiple).toBe(true);
  const workbook = new File(["xlsx"], "negociacao-2026.xlsx");
  fireEvent.change(input(), { target: { files: [workbook] } });
  fireEvent.click(button("Pré-visualizar"));
  await screen.findByRole("button", { name: "Aplicar" });
  const data = vi.mocked(importB3).mock.calls[0][0];
  expect(data.get("negociacao")).toBe(workbook);
  expect(data.getAll("operations")).toEqual(["negociacoes"]);
  expect(data.get("dry_run")).toBe("true");
  expect(importInter).not.toHaveBeenCalled();
  expect(screen.queryByRole("textbox", { name: /URA/ })).toBeNull();
});

it("edits only one execution even when two Inter transactions are identical", async () => {
  const first = preview.reports.negociacoes.actions[0];
  const second = {
    ...first,
    transaction: { ...first.transaction, fill_id: 4 },
  };
  const manual = {
    ...second,
    transaction: {
      ...second.transaction,
      current_currency_conversion_rate: "5.40",
      rate_source: "Manual",
    },
  };
  const submit = vi
    .mocked(importInter)
    .mockResolvedValueOnce({
      dry_run: true,
      reports: { negociacoes: { dry_run: true, actions: [first, second] } },
    })
    .mockResolvedValueOnce({
      dry_run: true,
      reports: { negociacoes: { dry_run: true, actions: [first, manual] } },
    })
    .mockResolvedValueOnce({ dry_run: false, reports: {} });
  setup();
  fireEvent.change(input(), { target: { files: [pdf("trades.pdf")] } });
  fireEvent.click(button("Pré-visualizar"));
  const fields = await screen.findAllByRole("textbox", {
    name: /URA.*Compra.*23\/12\/2026/,
  });
  expect(fields).toHaveLength(2);
  const [other, field] = fields;
  for (const input of fields) {
    expect(input.closest("tr")).toHaveTextContent("Compra 20 @ US$ 30.5886");
    expect(input.closest("tr")).not.toHaveTextContent(/#\d+/);
    expect(input).not.toHaveAccessibleName(/#\d+/);
  }
  field.focus();
  expect(field).toHaveValue("R$ 5,59");
  fireEvent.change(field, { target: { value: "5,40" } });
  expect(button("Aplicar")).toBeDisabled();
  expect(field).toHaveFocus();
  await waitFor(() => expect(button("Aplicar")).toBeEnabled());
  expect(field).toHaveFocus();
  expect(field.closest("tr")).not.toHaveTextContent("Manual");
  expect(
    within(field.closest("td")!).getByLabelText("Origem da cotação: Manual"),
  ).toBeInTheDocument();
  expect(other).toHaveValue("R$ 5,59");
  expect(field).toHaveValue("R$ 5,40");
  expect(
    within(other.closest("td")!).getByLabelText("Origem da cotação: CHTR"),
  ).toBeInTheDocument();
  fireEvent.click(button("Aplicar"));
  await waitFor(() => expect(submit).toHaveBeenCalledTimes(3));
  expect(submit.mock.calls.map(([fd]) => fd.get("dry_run"))).toEqual([
    "true",
    "true",
    "false",
  ]);
  for (const [fd] of submit.mock.calls.slice(1)) {
    expect(JSON.parse(String(fd.get("rate_overrides")))).toEqual([
      { fill_id: 4, rate: "5.40" },
    ]);
  }
});

it("shows the applied rate with the preview label, hides execution IDs and puts the source in a tooltip", async () => {
  const row = preview.reports.negociacoes.actions[0];
  const error = {
    ...row,
    action: "error",
    reason: "Cotação indisponível",
    transaction: { ...row.transaction, fill_id: 4 },
  };
  vi.mocked(importInter)
    .mockResolvedValueOnce(preview)
    .mockResolvedValueOnce({
      dry_run: false,
      reports: { negociacoes: { dry_run: false, actions: [row, error] } },
    });
  setup();
  fireEvent.change(input(), { target: { files: [pdf("trades.pdf")] } });
  fireEvent.click(button("Pré-visualizar"));
  fireEvent.click(await screen.findByRole("button", { name: "Aplicar" }));
  await screen.findByText("APLICADO");
  const table = screen.getByRole("table");
  expect(table).toHaveTextContent("Compra 20 @ US$ 30.5886");
  expect(table).toHaveTextContent("Cotação indisponível");
  expect(table).not.toHaveTextContent(/#\d+/);
  const applied = within(table)
    .getByText("Compra 20 @ US$ 30.5886 em 23/12/2026")
    .closest("tr")!;
  expect(applied).not.toHaveTextContent("CHTR");
  expect(within(applied).queryByRole("textbox")).toBeNull();
  const rate = within(applied).getByText("R$ 5,59").closest("td")!;
  expect(rate).toHaveTextContent("Cotação do dólar no dia da transação");
  fireEvent.mouseOver(within(rate).getByTestId("InfoOutlinedIcon"));
  expect(await screen.findByRole("tooltip")).toHaveTextContent(
    "Origem da cotação: CHTR",
  );
});

it("allows filling a missing quote and undoing the edit", async () => {
  const row = preview.reports.negociacoes.actions[0];
  const missing = {
    ...row,
    action: "error",
    reason: "PTAX indisponível",
    transaction: {
      ...row.transaction,
      current_currency_conversion_rate: undefined,
      rate_source: undefined,
    },
  };
  vi.mocked(importInter)
    .mockResolvedValueOnce({
      dry_run: true,
      reports: { negociacoes: { dry_run: true, actions: [missing] } },
    })
    .mockResolvedValueOnce(preview);
  setup();
  fireEvent.change(input(), { target: { files: [pdf("trades.pdf")] } });
  fireEvent.click(button("Pré-visualizar"));
  const field = await screen.findByRole("textbox", { name: /URA.*Compra/ });
  expect(field.closest("tr")).toHaveTextContent("PTAX indisponível");
  expect(field.closest("tr")).toHaveTextContent("Compra 20 @ US$ 30.5886");
  expect(field).toHaveValue("");
  fireEvent.change(field, { target: { value: "1" } });
  expect(button("Aplicar")).toBeDisabled();
  fireEvent.change(field, { target: { value: "5,59" } });
  await waitFor(() => expect(button("Aplicar")).toBeEnabled());
  expect(field.closest("tr")).toHaveTextContent("Transação criada");
  fireEvent.click(screen.getByRole("button", { name: /Restaurar.*URA/ }));
  expect(field).toHaveValue("");
  expect(screen.getByText(/PTAX indisponível/)).toBeInTheDocument();
});

it("discards edits on back and ignores a late response for the old PDF", async () => {
  let resolve!: (result: typeof preview) => void;
  const submit = vi
    .mocked(importInter)
    .mockResolvedValueOnce(preview)
    .mockImplementationOnce(
      () =>
        new Promise((done) => {
          resolve = done;
        }),
    )
    .mockResolvedValueOnce(preview)
    .mockResolvedValueOnce({ dry_run: false, reports: {} });
  setup();
  fireEvent.change(input(), { target: { files: [pdf("a.pdf")] } });
  fireEvent.click(button("Pré-visualizar"));
  const field = await screen.findByRole("textbox", { name: /URA.*Compra/ });
  fireEvent.change(field, { target: { value: "5,40" } });
  await waitFor(() => expect(submit).toHaveBeenCalledTimes(2));
  fireEvent.click(button("Voltar"));
  fireEvent.change(input(), { target: { files: [pdf("b.pdf")] } });
  fireEvent.click(button("Pré-visualizar"));
  await screen.findByRole("button", { name: "Aplicar" });
  resolve({
    ...preview,
    reports: { negociacoes: { dry_run: true, actions: [] } },
  });
  expect(
    await screen.findByRole("textbox", { name: /URA.*Compra/ }),
  ).toHaveValue("R$ 5,59");
  fireEvent.click(button("Aplicar"));
  await waitFor(() => expect(submit).toHaveBeenCalledTimes(4));
  for (const [fd] of submit.mock.calls.slice(2)) {
    expect(fd.has("rate_overrides")).toBe(false);
  }
});
