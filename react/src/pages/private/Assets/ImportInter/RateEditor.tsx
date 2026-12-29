import RestoreIcon from "@mui/icons-material/Restore";
import IconButton from "@mui/material/IconButton";
import InputAdornment from "@mui/material/InputAdornment";
import TextField from "@mui/material/TextField";

import { NumericFormat } from "react-number-format";
import type { ImportActionEntry } from "../Import/types";
import { type RateEdits, validRate } from "./rates";

export default function RateEditor({
  entry,
  edits,
  onChange,
  disabled,
}: {
  entry: ImportActionEntry;
  edits: RateEdits;
  onChange: (edits: RateEdits) => void;
  disabled: boolean;
}) {
  const { code, transaction: tx } = entry;
  if (!tx?.fill_id) return null;
  const { fill_id, action, operation_date } = tx;
  const date = operation_date.split("-").reverse().join("/");
  const label = [
    `#${fill_id}`,
    code,
    action === "BUY" ? "Compra" : "Venda",
    date,
  ].join(" · ");
  const edit = edits[fill_id];
  const invalid = edit !== undefined && !validRate(edit);
  const source =
    edit !== undefined ? "Manual" : (tx.rate_source ?? "Cotação indisponível");
  const restore = () => {
    const next = { ...edits };
    delete next[fill_id];
    onChange(next);
  };
  return (
    <NumericFormat
      customInput={TextField}
      valueIsNumericString
      prefix="R$ "
      thousandSeparator="."
      decimalSeparator=","
      decimalScale={2}
      fixedDecimalScale
      allowNegative={false}
      label="Dólar"
      sx={{ width: 160, mt: 0.5 }}
      size="small"
      disabled={disabled}
      value={edit ?? tx.current_currency_conversion_rate ?? ""}
      onValueChange={({ value }, event) => {
        if (event.source === "event") onChange({ ...edits, [fill_id]: value });
      }}
      inputProps={{ "aria-label": `Dólar · ${label}`, inputMode: "decimal" }}
      error={invalid}
      helperText={invalid ? "Informe de R$ 1,01 a R$ 999.999,99" : source}
      InputLabelProps={{ shrink: true }}
      InputProps={{
        endAdornment: edit !== undefined && (
          <InputAdornment position="end">
            <IconButton
              size="small"
              aria-label={`Restaurar cotação de ${label}`}
              disabled={disabled}
              onClick={restore}
            >
              <RestoreIcon fontSize="small" />
            </IconButton>
          </InputAdornment>
        ),
      }}
    />
  );
}
