import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { AxiosError, type AxiosResponse } from "axios";
import { afterEach, expect, it, vi } from "vitest";
import { apiProvider } from "../../../../api/methods";
import {
  SearchTestProvider,
  searchClient,
} from "../../../../test/fullHistorySearch";
import ImportInter from "./index";
import type { PreviewRow } from "./logic";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
const purchase: PreviewRow = {
  key: "a",
  file: "card",
  original: "LOJA A",
  merchant: "loja",
  original_date: "2026-10-31",
  date: "2026-10-31",
  amount: "40.00",
  number: 1,
  count: 3,
  source: "Cartão de crédito",
  description: "Loja",
  category: "Casa",
  confidence: { description: 0.6 },
  review: ["description"],
  reason: "",
  editable: true,
  included: true,
};
const other: PreviewRow = {
  ...purchase,
  file: "checking",
  key: "b",
  original: "LOJA B",
  count: 1,
  amount: "25.55",
  review: [],
};
const card = new File(
  ['"Data","Lançamento","Categoria","Tipo","Valor"\n'],
  "fatura.csv",
);
const ofx = new File(["extrato"], "extrato.ofx");
const result = {
  dry_run: false,
  purchases: 2,
  additional_installments: 2,
  skipped: 0,
  already_imported: 0,
};
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const click = (name: string | RegExp) => fireEvent.click(button(name));
const response = (data: unknown) => ({ data }) as AxiosResponse;

async function setup(rows: PreviewRow[], files = [card, ofx]) {
  const client = searchClient();
  client.setQueryData(["bank-accounts"], {
    results: [
      { id: 3, description: "Inter", is_default: true, is_active: true },
    ],
  });
  vi.spyOn(apiProvider, "get").mockResolvedValue(response({ results: [] }));
  const post = vi
    .spyOn(apiProvider, "post")
    .mockResolvedValueOnce(response({ dry_run: true, rows }))
    .mockResolvedValue(response(result));
  render(
    <SearchTestProvider client={client}>
      <ImportInter onClose={vi.fn()} />
    </SearchTestProvider>,
  );
  fireEvent.change(document.querySelector('input[type="file"]')!, {
    target: { files },
  });
  await waitFor(() => expect(button("Pré-visualizar")).toBeEnabled());
  click("Pré-visualizar");
  await screen.findByText("LOJA A");
  return post;
}

it("keeps the card, drops a checking CSV and PDF, and applies reviewed shares across file filters", async () => {
  const post = await setup(
    [purchase, other],
    [
      card,
      new File(["conta"], "extrato.csv"),
      new File(["pdf"], "extrato.pdf"),
      ofx,
    ],
  );
  const [url, data] = post.mock.calls[0];
  expect(url).toBe("expenses/inter_import");
  const preview = data as FormData;
  expect(preview.get("card")).toBe(card);
  expect(preview.get("checking")).toBe(ofx);
  expect(preview.get("account_id")).toBe("3");
  expect(preview.get("dry_run")).toBe("true");
  expect(preview.has("rows")).toBe(false);
  const first = within(screen.getByRole("article", { name: "LOJA A" }));
  expect(first.getByText("Revisar sugestão")).toBeVisible();
  expect(button("Aplicar")).toBeEnabled();
  expect(first.queryByLabelText("Restaurar valor original")).toBeNull();
  const amount = first.getByLabelText("Valor");
  fireEvent.change(amount, { target: { value: "20" } });
  expect(first.getByText(/3 ×.*20,00.*60,00/)).toBeVisible();
  expect(first.getByText(/30\/11\/2026/)).toBeInTheDocument();
  fireEvent.click(first.getByLabelText("Restaurar valor original"));
  expect(amount).toHaveValue("R$ 40,00");
  expect(first.queryByLabelText("Restaurar valor original")).toBeNull();
  fireEvent.click(first.getByLabelText("Abrir calculadora"));
  const calculation = await screen.findByLabelText("Cálculo");
  fireEvent.change(calculation, { target: { value: "40/2" } });
  fireEvent.keyDown(calculation, { key: "Enter" });
  await waitFor(() => expect(button("Aplicar")).toBeEnabled());
  fireEvent.change(first.getByLabelText("Descrição"), {
    target: { value: "Reforma" },
  });
  const copyName = first.getByRole("button", {
    name: /Aplicar nome à outra despesa/,
  });
  expect(first.getByLabelText("Descrição").parentElement).toContainElement(
    copyName,
  );
  fireEvent.click(copyName);
  fireEvent.mouseDown(screen.getByRole("combobox", { name: "Arquivo" }));
  fireEvent.click(await screen.findByRole("option", { name: "Fatura" }));
  expect(screen.queryByText("LOJA B")).toBeNull();
  expect(screen.getByText(/2 despesas ·.*45,55/)).toBeVisible();
  click("Aplicar");
  await screen.findByText("Despesas criadas · 4");
  expect(screen.getByText("Ignoradas · 0")).toBeVisible();
  const apply = post.mock.calls[1][1] as FormData;
  expect(apply.get("dry_run")).toBe("false");
  expect(JSON.parse(String(apply.get("rows")))).toEqual([
    expect.objectContaining({
      key: "a",
      description: "Reforma",
      value: "20.00",
    }),
    expect.objectContaining({
      key: "b",
      description: "Reforma",
      value: "25.55",
    }),
  ]);
});

it("copies the category inline only to included expenses at the same merchant", async () => {
  await setup([
    { ...purchase, category: "" },
    { ...other, category: "" },
    { ...other, key: "c", original: "LOJA C", category: "" },
    { ...other, key: "d", original: "LOJA D", category: "", merchant: "outro" },
    { ...other, key: "e", original: "LOJA E", category: "", included: false },
  ]);
  const category = (name: string) =>
    within(screen.getByRole("article", { name })).getByLabelText("Categoria");
  fireEvent.keyDown(category("LOJA A"), { key: "ArrowDown" });
  fireEvent.click(await screen.findByRole("option", { name: "Casa" }));
  const copy = button(
    "Aplicar categoria às outras 2 despesas deste estabelecimento",
  );
  expect(category("LOJA A").parentElement).toContainElement(copy);
  fireEvent.mouseOver(copy);
  expect(await screen.findByRole("tooltip")).toHaveTextContent(
    "Aplicar às outras 2 despesas deste estabelecimento",
  );
  fireEvent.click(copy);
  expect(screen.queryByRole("listbox")).toBeNull();
  expect(copy).not.toBeInTheDocument();
  expect(category("LOJA B")).toHaveValue("Casa");
  expect(category("LOJA C")).toHaveValue("Casa");
  expect(category("LOJA D")).toHaveValue("");
});

it("shows missing categories in review, allows removal and restores a standalone installment", async () => {
  const post = await setup([
    { ...purchase, category: "" },
    {
      ...other,
      included: false,
      number: 2,
      count: 5,
      reason: "Parcela posterior",
      date: "2026-11-30",
    },
  ]);
  expect(button("Aplicar")).toBeDisabled();
  expect(screen.queryByText(/Ver pendências/)).toBeNull();
  click(/Revisar · 1/);
  fireEvent.keyDown(screen.getByLabelText("Categoria"), { key: "ArrowDown" });
  fireEvent.click(await screen.findByRole("option", { name: "Casa" }));
  click(/Despesas · 1/);
  click("Ignorar");
  click(/Ignoradas · 2/);
  fireEvent.click(
    within(screen.getByRole("article", { name: "LOJA B" })).getByText(
      "Incluir",
    ),
  );
  click(/Despesas · 1/);
  expect(screen.getByText("Somente esta parcela")).toBeVisible();
  fireEvent.change(screen.getByLabelText("Data da parcela"), {
    target: { value: "2026-11-29" },
  });
  click("Aplicar");
  await screen.findByText("Importação concluída");
  expect(
    JSON.parse(String((post.mock.calls[1][1] as FormData).get("rows"))),
  ).toEqual([expect.objectContaining({ key: "b", date: "2026-11-29" })]);
});

it("auto-applies calculator edits and retains them on row validation errors", async () => {
  const post = await setup([purchase], [card]);
  const amount = screen.getByLabelText("Valor");
  const calculator = button("Abrir calculadora");
  expect(amount.parentElement).toContainElement(calculator);
  fireEvent.click(calculator);
  const input = await screen.findByLabelText("Cálculo");
  await waitFor(() => expect(input).toHaveFocus());
  fireEvent.change(input, { target: { value: "40/3" } });
  expect(amount).toHaveValue("R$ 13,33");
  fireEvent.keyDown(input, { key: "Escape" });
  await waitFor(() => expect(button("Aplicar")).toBeEnabled());
  expect(screen.getByText(/1 despesa ·.*13,33/)).toBeVisible();
  const error = new AxiosError();
  error.response = response({
    row: "a",
    errors: { category: ["Categoria inativa"] },
  });
  post.mockRejectedValueOnce(error);
  click("Aplicar");
  await screen.findByText(/LOJA A · Categoria inativa/);
  expect(screen.getByText(/1 despesa ·.*13,33/)).toBeVisible();
  expect(post).toHaveBeenCalledTimes(2);
});

it("requires a source for an unidentified debit and never offers to include a credit", async () => {
  const post = await setup(
    [
      { ...purchase, file: "checking", count: 1, source: "", review: [] },
      {
        ...other,
        editable: false,
        included: false,
        reason: "Entrada ou estorno",
        amount: "-20.00",
      },
    ],
    [ofx],
  );
  expect(button("Aplicar")).toBeDisabled();
  click(/Revisar · 1/);
  fireEvent.keyDown(screen.getByLabelText("Fonte"), { key: "ArrowDown" });
  fireEvent.click(
    await screen.findByRole("option", { name: "Cartão de crédito" }),
  );
  click(/Ignoradas · 1/);
  expect(screen.getByText("Entrada ou estorno")).toBeVisible();
  expect(screen.queryByText("Incluir")).toBeNull();
  click("Aplicar");
  await screen.findByText("Importação concluída");
  expect(
    JSON.parse(String((post.mock.calls[1][1] as FormData).get("rows"))),
  ).toEqual([
    expect.objectContaining({ key: "a", source: "Cartão de crédito" }),
  ]);
});

it("shows possible matches outside the batch and restores only the chosen charge", async () => {
  const match = {
    description: "Reforma",
    category: "Casa",
    source: "Cartão de crédito",
    date: "2026-10-31",
    total: "60.00",
    installments: 3,
    half: true,
  };
  const excluded = {
    ...purchase,
    match,
    reason: "Possível duplicata",
    included: false,
  };
  const post = await setup(
    [
      excluded,
      { ...excluded, key: "b", original: "LOJA B" },
      {
        ...purchase,
        original: "PAGTO",
        key: "c",
        included: false,
        editable: false,
        reason: "Pagamento da fatura",
      },
    ],
    [card],
  );
  expect(button("Aplicar")).toBeDisabled();
  expect(screen.queryByText("2 possíveis duplicatas")).toBeNull();
  const first = within(screen.getByRole("article", { name: "LOJA A" }));
  expect(first.getByText(/Possível duplicata · metade do valor/)).toBeVisible();
  expect(first.getByText(/Reforma.*60,00 em 3 parcelas/)).toBeVisible();
  expect(
    first.getByText(/31\/10\/2026 · Cartão de crédito · Casa/),
  ).toBeVisible();
  expect(screen.getAllByText("Incluir")).toHaveLength(2);
  fireEvent.click(first.getByText("Incluir"));
  expect(screen.queryByText("LOJA A")).toBeNull();
  expect(screen.getByText("LOJA B")).toBeVisible();
  expect(screen.queryByText("1 possível duplicata")).toBeNull();
  expect(button("Ignoradas · 2")).toBeEnabled();
  expect(screen.getByText(/1 despesa ·.*40,00/)).toBeVisible();
  click("Aplicar");
  await screen.findByText("Importação concluída");
  const payload = JSON.parse(
    String((post.mock.calls[1][1] as FormData).get("rows")),
  );
  expect(payload).toEqual([
    expect.objectContaining({ key: "a", value: "40.00" }),
  ]);
  expect(payload[0]).not.toHaveProperty("match");
});

it("explains the combined total and lets either purchase be included independently", async () => {
  const match = {
    description: "Jantar",
    category: "Casa",
    source: "Cartão de crédito",
    date: "2026-10-31",
    total: "65.55",
    installments: 1,
    half: false,
  };
  const first = {
    ...purchase,
    count: 1,
    included: false,
    reason: "Possível duplicata",
  };
  const second = {
    ...first,
    key: "b",
    original: "LOJA B",
    date: "2026-10-30",
    original_date: "2026-10-30",
    amount: "25.55",
  };
  const post = await setup(
    [
      {
        ...first,
        match: {
          ...match,
          paired_with: { date: second.date, amount: second.amount },
        },
      },
      {
        ...second,
        match: {
          ...match,
          paired_with: { date: first.date, amount: first.amount },
        },
      },
    ],
    [card],
  );
  expect(screen.getAllByText(/duas compras juntas/)).toHaveLength(2);
  expect(screen.getAllByText(/Jantar.*65,55/)).toHaveLength(2);
  expect(screen.getByText(/40,00 \+.*25,55 de 30\/10\/2026/)).toBeVisible();
  expect(screen.getByText(/25,55 \+.*40,00 de 31\/10\/2026/)).toBeVisible();
  fireEvent.click(
    within(screen.getByRole("article", { name: "LOJA B" })).getByText(
      "Incluir",
    ),
  );
  expect(screen.getByText("LOJA A")).toBeVisible();
  click("Aplicar");
  await screen.findByText("Importação concluída");
  const payload = JSON.parse(
    String((post.mock.calls[1][1] as FormData).get("rows")),
  );
  expect(payload).toEqual([
    expect.objectContaining({ key: "b", value: "25.55" }),
  ]);
});
