import type { ImportResponse, ImportTransaction } from "../Import/types";

type RateGroup = Pick<ImportTransaction, "operation_date" | "action"> & {
  code: string;
};
export type RateEdits = Record<string, RateGroup & { rate: string }>;

export const validRate = (rate: string) =>
  Number(rate) > 1 && Number(rate) <= 999999.99;

export function rateGroups(response: ImportResponse) {
  const groups = new Map<string, ImportTransaction & { code: string }>();
  for (const { code, transaction } of response.reports.negociacoes?.actions ??
    []) {
    if (!code || !transaction) continue;
    const key = [code, transaction.operation_date, transaction.action].join(
      ":",
    );
    groups.set(key, { code, ...transaction });
  }
  return groups;
}
