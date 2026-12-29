import RestoreIcon from "@mui/icons-material/Restore";
import IconButton from "@mui/material/IconButton";
import InputAdornment from "@mui/material/InputAdornment";
import Stack from "@mui/material/Stack";
import TextField from "@mui/material/TextField";
import Typography from "@mui/material/Typography";

import { NumberFormat } from "../../../../design-system";
import type { ImportResponse } from "../Import/types";
import { type RateEdits, validRate } from "./rates";

export default function RateEditor({
  response,
  edits,
  onChange,
  disabled,
}: {
  response: ImportResponse;
  edits: RateEdits;
  onChange: (edits: RateEdits) => void;
  disabled: boolean;
}) {
  const rows = response.reports.negociacoes?.actions ?? [];
  if (!rows.some((row) => row.transaction?.fill_id)) return null;

  return (
    <Stack spacing={2} mb={3}>
      <Typography variant="subtitle1">Cotação do dólar na carteira</Typography>
      <Stack direction="row" flexWrap="wrap" gap={2}>
        {rows.map(({ code, transaction: tx }) => {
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
            edit !== undefined
              ? "Manual"
              : (tx.rate_source ?? "Cotação indisponível");
          const restore = () => {
            const next = { ...edits };
            delete next[fill_id];
            onChange(next);
          };
          return (
            <TextField
              key={fill_id}
              label={label}
              sx={{ width: { xs: "100%", sm: 300 } }}
              size="small"
              disabled={disabled}
              value={edit ?? tx.current_currency_conversion_rate ?? ""}
              onChange={(event) =>
                onChange({
                  ...edits,
                  [fill_id]: String(event.target.value ?? ""),
                })
              }
              error={invalid}
              helperText={
                invalid
                  ? "Informe de R$ 1,01 a R$ 999.999,99"
                  : `${tx.quantity} × US$ ${tx.price} · ${source}`
              }
              InputLabelProps={{ shrink: true }}
              InputProps={{
                inputComponent: NumberFormat,
                inputProps: {
                  prefix: "R$ ",
                  decimalScale: 2,
                  fixedDecimalScale: true,
                },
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
        })}
      </Stack>
    </Stack>
  );
}
