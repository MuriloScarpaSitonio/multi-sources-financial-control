import RestoreIcon from "@mui/icons-material/Restore";
import IconButton from "@mui/material/IconButton";
import InputAdornment from "@mui/material/InputAdornment";
import TextField from "@mui/material/TextField";

import { NumericFormat } from "react-number-format";

import { InfoIconTooltip } from "../../../../design-system/components";
import { RATE_LABEL, rateSourceLabel } from "../Import/logic";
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
    code,
    action === "BUY" ? "Compra" : "Venda",
    `${tx.quantity} @ US$ ${tx.price}`,
    date,
  ].join(" · ");
  const edit = edits[fill_id];
  const invalid = edit !== undefined && !validRate(edit);
  const source = edit !== undefined ? "Manual" : tx.rate_source;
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
      label={RATE_LABEL}
      variant="standard"
      sx={{ width: 205, mt: 0.5 }}
      size="small"
      disabled={disabled}
      value={edit ?? tx.current_currency_conversion_rate ?? ""}
      onValueChange={({ value }, event) => {
        if (event.source === "event") onChange({ ...edits, [fill_id]: value });
      }}
      inputProps={{
        "aria-label": `${RATE_LABEL} · ${label}`,
        inputMode: "decimal",
      }}
      error={invalid}
      helperText={invalid ? "Informe de R$ 1,01 a R$ 999.999,99" : undefined}
      InputLabelProps={{ shrink: true }}
      InputProps={{
        endAdornment: (
          <InputAdornment position="end">
            <InfoIconTooltip text={rateSourceLabel(source)} />
            {edit !== undefined && (
              <IconButton
                size="small"
                aria-label={`Restaurar cotação de ${label}`}
                disabled={disabled}
                onClick={restore}
              >
                <RestoreIcon fontSize="small" />
              </IconButton>
            )}
          </InputAdornment>
        ),
      }}
    />
  );
}
