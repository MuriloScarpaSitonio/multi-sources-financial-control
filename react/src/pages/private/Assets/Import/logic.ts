export const RATE_LABEL = "Cotação do dólar no dia da transação";

export const rateSourceLabel = (source?: string) =>
  `Origem da cotação: ${source ?? "Cotação indisponível"}`;

// Percent change previous -> new; null when there's no usable baseline.
export const priceDiffPct = (
  previous: string | null | undefined,
  next: string | null | undefined,
): number | null => {
  const prev = Number(previous);
  const cur = Number(next);
  if (!previous || !Number.isFinite(prev) || prev === 0 || !Number.isFinite(cur)) {
    return null;
  }
  return ((cur - prev) / prev) * 100;
};
