export type ImportOperation =
  | "negociacoes"
  | "renda_fixa"
  | "tesouro"
  | "proventos";

export type ImportTransaction = {
  fill_id?: number;
  current_currency_conversion_rate?: string;
  rate_source?: string;
  action: string;
  price: string;
  quantity: string;
  operation_date: string;
};

export type ImportIncome = {
  type: string;
  amount: string;
  currency: string;
  operation_date: string;
};

export type ImportActionEntry = {
  code?: string | null;
  action: string;
  reason?: string;
  description?: string;
  asset_pk?: number;
  type?: string;
  new_price?: string;
  previous_price?: string | null;
  transactions?: ImportTransaction[];
  transaction?: ImportTransaction;
  income?: ImportIncome;
};

export type ImportOperationReport = {
  dry_run: boolean;
  actions: ImportActionEntry[];
  workbook_dt?: string;
  posicao_path?: string | null;
  negociacao_path?: string | null;
  proventos_path?: string | null;
};

export type ImportResponse = {
  dry_run: boolean;
  reports: Partial<Record<ImportOperation, ImportOperationReport>>;
};
