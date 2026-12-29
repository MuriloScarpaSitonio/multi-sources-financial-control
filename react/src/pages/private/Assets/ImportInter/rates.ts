export type RateEdits = Record<number, string>;

export const validRate = (rate: string) =>
  Number(rate) > 1 && Number(rate) <= 999999.99;
