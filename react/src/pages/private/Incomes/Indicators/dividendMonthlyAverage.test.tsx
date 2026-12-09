import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { expect, it, vi } from "vitest";

import { getSumCredited } from "../api";
import { useDividendMonthlyAverage } from "./hooks";

vi.mock("../api", () => ({ getSumCredited: vi.fn() }));

it("averages four quarterly payments across all twelve completed months", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  try {
    vi.setSystemTime(new Date(2026, 2, 31));
    vi.mocked(getSumCredited).mockResolvedValue({ total: 4 * 3000 });
    const client = new QueryClient();
    const wrapper = ({ children }: PropsWithChildren) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
    const { result } = renderHook(() => useDividendMonthlyAverage(), { wrapper });
    await waitFor(() => expect(result.current.data).toBe(1000));
    expect(getSumCredited).toHaveBeenCalledWith({
      startDate: new Date(2025, 2, 1),
      endDate: new Date(2026, 1, 28),
    });
  } finally {
    vi.useRealTimers();
  }
});
