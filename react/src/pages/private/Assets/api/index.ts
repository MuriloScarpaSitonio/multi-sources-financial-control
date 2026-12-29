import qs from "qs";

import { apiProvider } from "../../../../api/methods";
import { ApiListResponse, RawDateString } from "../../../../types";
import { AssetCurrencies } from "../consts";
import type { B3ImportResponse } from "../ImportB3/types";
import { GroupBy, Kinds } from "../Reports/types";
import {
  Asset,
  AssetWrite,
  Income,
  OperationPeriod,
  SimulatedAsset,
  Transaction,
} from "./models";

const RESOURCE = "assets";
const IMPORT_TIMEOUT_MS = 120_000;

// Pass FormData directly; axios derives the multipart boundary itself.
export const importB3 = async (formData: FormData): Promise<B3ImportResponse> =>
  (
    await apiProvider.post(`${RESOURCE}/b3_import`, formData, {
      timeout: IMPORT_TIMEOUT_MS,
    })
  ).data;

export const importInter = async (formData: FormData): Promise<B3ImportResponse> =>
  (
    await apiProvider.post(`${RESOURCE}/inter_import`, formData, {
      timeout: IMPORT_TIMEOUT_MS,
    })
  ).data;

type AssetsIndicatorsResponse = {
  ROI: number;
  ROI_closed: number;
  ROI_opened: number;
  total: number;
  total_diff_percentage: number;
  yield_on_cost?: number;
};

export const getIndicators = async (params?: {
  includeYield?: boolean;
}): Promise<AssetsIndicatorsResponse> =>
  (
    await apiProvider.get(`${RESOURCE}/indicators`, {
      params: { include_yield: params?.includeYield },
    })
  ).data;

type AssetsGrowthResponse = {
  current_total: number;
  historical_total: number | null;
  historical_date: string | null;
  growth_percentage: number | null;
};

export const getGrowth = async (params: {
  months?: number;
  years?: number;
}): Promise<AssetsGrowthResponse> =>
  (await apiProvider.get(`${RESOURCE}/growth`, { params })).data;

export const getReports = async (params: {
  opened?: boolean;
  closed?: boolean;
  percentage?: boolean;
  current?: boolean;
  group_by: GroupBy;
  kind: Kinds;
}): Promise<
  { total: number; type?: string; sector?: string; objective?: string }[]
> =>
  (
    await apiProvider.get(`${RESOURCE}/reports`, {
      params,
    })
  ).data;

type Params = {
  page?: number;
  page_size?: number;
  ordering?: string;
  code?: string;
  status?: "OPENED" | "CLOSED";
  type?: string[];
  emergency_fund?: boolean;
};
export const getAssets = async (
  params: Params = {},
): Promise<ApiListResponse<Asset>> =>
  (
    await apiProvider.get(RESOURCE, {
      params,
      paramsSerializer: (params: Params) =>
        qs.stringify(params, { arrayFormat: "repeat" }),
    })
  ).data;

export const editAsset = async ({
  id,
  data,
}: {
  id: number;
  data: Omit<AssetWrite, "id" | "indexer"> & { indexer: string | null };
}): Promise<AssetWrite> =>
  (await apiProvider.put(`${RESOURCE}/${id}`, data)).data;

export const createAsset = async (data: {
  type: string;
  code?: string;
  objective: string;
  currency: string;
  is_held_in_self_custody: boolean;
  description?: string;
  liquidity_type?: string | null;
  maturity_date?: string | null;
  indexer?: string | null;
}): Promise<AssetWrite> => (await apiProvider.post(RESOURCE, data)).data;

export const getAssetTransactions = async ({
  assetId,
  params = {},
}: {
  assetId: number;
  params: {
    page?: number;
    page_size?: number;
    ordering?: string;
  };
}): Promise<ApiListResponse<Transaction>> =>
  (await apiProvider.get(`${RESOURCE}/${assetId}/transactions`, { params }))
    .data;

export const getAssetIncomes = async ({
  assetId,
  params = {},
}: {
  assetId: number;
  params: {
    page?: number;
    page_size?: number;
    ordering?: string;
  };
}): Promise<ApiListResponse<Income>> =>
  (await apiProvider.get(`${RESOURCE}/${assetId}/incomes`, { params })).data;

export const getAssetsMinimalData = async (params?: {
  status?: "OPENED" | "CLOSED";
  type?: string[];
}): Promise<
  {
    code: string;
    currency: AssetCurrencies;
    pk: number;
    type: string;
    is_held_in_self_custody: boolean;
    quantity_balance: number;
  }[]
> =>
  (
    await apiProvider.get(`${RESOURCE}/minimal_data`, {
      params,
      paramsSerializer: (params: Params) =>
        qs.stringify(params, { arrayFormat: "repeat" }),
    })
  ).data;

export const simulateTransaction = async ({
  assetId,
  data,
}: {
  assetId: number;
  data: { quantity: number; price?: number; total?: number };
}): Promise<{ new: SimulatedAsset; old: SimulatedAsset }> =>
  (await apiProvider.post(`${RESOURCE}/${assetId}/transactions/simulate`, data))
    .data;

export const deleteAsset = async (id: number) =>
  (await apiProvider.Delete(`${RESOURCE}/${id}`)).data;

export const getTotalInvestedHistory = async (params?: {
  startDate?: Date;
  endDate?: Date;
}): Promise<{ total: number; operation_date: RawDateString }[]> =>
  (
    await apiProvider.get(`${RESOURCE}/total_invested_history`, {
      params: {
        start_date: params?.startDate?.toLocaleDateString("pt-br"),
        end_date: params?.endDate?.toLocaleDateString("pt-br"),
      },
    })
  ).data;

export const updateAssetPrice = async ({
  id,
  data,
}: {
  id: number;
  data: { current_price: number };
}): Promise<AssetWrite> =>
  (await apiProvider.patch(`${RESOURCE}/${id}/update_price`, data)).data;

export const getAssetOperationPeriods = async (
  assetId: number,
): Promise<OperationPeriod[]> =>
  (await apiProvider.get(`${RESOURCE}/${assetId}/operation_periods`)).data;

export const getEmergencyFundTotal = async (): Promise<{ total: number }> =>
  (await apiProvider.get(`${RESOURCE}/emergency-fund-total`)).data;
