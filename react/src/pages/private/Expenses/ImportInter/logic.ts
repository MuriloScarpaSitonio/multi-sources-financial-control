import { apiProvider } from "../../../../api/methods";

export const fileLabels = { card: "Fatura", checking: "Extrato" };
export type Slot = keyof typeof fileLabels;
export type Files = Partial<Record<Slot, File>>;
export type Suggestion = "description" | "category";

export type PreviewRow = {
  key: string;
  file: Slot;
  original: string;
  original_date: string;
  date: string;
  amount: string;
  number: number;
  count: number;
  source: string;
  merchant: string;
  description: string;
  category: string;
  confidence: Partial<Record<Suggestion, number>>;
  review: Suggestion[];
  match?: {
    description: string;
    category: string;
    date: string;
    source: string;
    total: string;
    installments: number;
    half: boolean;
    paired_with?: { date: string; amount: string };
  } | null;
  reason: string;
  editable: boolean;
  included: boolean;
};

export type Row = PreviewRow & {
  value: number | "";
  chooseSource: boolean;
  editedName?: boolean;
  editedCategory?: boolean;
};
export type Result = {
  dry_run: false;
  purchases: number;
  additional_installments: number;
  skipped: number;
  already_imported: number;
};

export function startReview(row: PreviewRow): Row {
  return { ...row, value: Number(row.amount), chooseSource: !row.source };
}

export function invalidField(row: Row) {
  if (!row.description.trim()) return "description";
  if (!row.category) return "category";
  if (!row.source) return "source";
  if (!row.date) return "date";
  if (!(Number(row.value) > 0)) return "value";
}

export function needsReview(row: Row) {
  return row.included && (!!invalidField(row) || row.review.length > 0);
}

export const cents = (value: number | "") => Math.round(Number(value) * 100);
export const money = (value: number) =>
  value.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

export function totals(included: Row[]) {
  let total = 0,
    future = 0,
    extra = 0;
  for (const row of included) {
    const additional = row.number === 1 ? row.count - 1 : 0;
    total += cents(row.value);
    extra += additional;
    future += cents(row.value) * additional;
  }
  return { total: total / 100, future: future / 100, extra };
}

export function editRows(
  rows: Row[],
  current: Row,
  patch: Partial<Row>,
  copy?: Suggestion,
) {
  return rows.map((row) => {
    if (
      copy
        ? !row.included || row.merchant !== current.merchant
        : row.key !== current.key
    )
      return row;
    return {
      ...row,
      ...patch,
      editedName: "description" in patch ? !copy : row.editedName,
      editedCategory: "category" in patch ? !copy : row.editedCategory,
      review: row.review.filter((field) => !(field in patch)),
    };
  });
}

export async function importInter(
  accountId: number,
  files: Files,
  included?: Row[],
): Promise<{ dry_run: true; rows: PreviewRow[] } | Result> {
  const data = new FormData();
  data.append("account_id", String(accountId));
  data.append("dry_run", String(!included));
  for (const [slot, file] of Object.entries(files))
    if (file) data.append(slot, file);
  if (included) {
    data.append(
      "rows",
      JSON.stringify(
        included.map(({ key, description, category, source, date, value }) => ({
          key,
          description: description.trim(),
          category,
          source,
          date,
          value: Number(value).toFixed(2),
        })),
      ),
    );
  }
  return (
    await apiProvider.post("expenses/inter_import", data, { timeout: 120_000 })
  ).data;
}
