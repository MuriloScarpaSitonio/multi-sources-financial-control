import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import B3ImportDrawer from "../ImportB3";
import { importB3, importInter } from "../api";
import InterImportDrawer from "../ImportInter";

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
  expect(
    await screen.findByText(/US\$ 30.5886.*5.59.*CHTR/),
  ).toBeInTheDocument();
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
});
