import RestoreIcon from "@mui/icons-material/Restore";
import IconButton from "@mui/material/IconButton";
import InputAdornment from "@mui/material/InputAdornment";
import Stack from "@mui/material/Stack";
import TextField from "@mui/material/TextField";
import Typography from "@mui/material/Typography";

import { NumberFormat } from "../../../../design-system";
import type { ImportResponse } from "../Import/types";
import { rateGroups, type RateEdits, validRate } from "./rates";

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
  const groups = rateGroups(response);
  if (!groups.size) return null;

  return (
    <Stack spacing={2} mb={3}>
      <Typography variant="subtitle1">Cotação do dólar na carteira</Typography>
      <Stack direction="row" flexWrap="wrap" gap={2}>
        {Array.from(groups, ([key, tx]) => {
          const { code, action, operation_date } = tx;
          const date = operation_date.split("-").reverse().join("/");
          const label = [
            code,
            action === "BUY" ? "Compra" : "Venda",
            date,
          ].join(" · ");
          const edit = edits[key];
          const invalid = !!edit && !validRate(edit.rate);
          const restore = () => {
            const next = { ...edits };
            delete next[key];
            onChange(next);
          };
          return (
            <TextField
              key={key}
              label={label}
              sx={{ width: { xs: "100%", sm: 260 } }}
              size="small"
              disabled={disabled}
              value={edit?.rate ?? tx.current_currency_conversion_rate ?? ""}
              onChange={(event) =>
                onChange({
                  ...edits,
                  [key]: {
                    code,
                    action,
                    operation_date,
                    rate: String(event.target.value ?? ""),
                  },
                })
              }
              error={invalid}
              helperText={
                invalid
                  ? "Informe de R$ 1,01 a R$ 999.999,99"
                  : edit
                    ? "Manual"
                    : (tx.rate_source ?? "Cotação indisponível")
              }
              InputLabelProps={{ shrink: true }}
              InputProps={{
                inputComponent: NumberFormat,
                inputProps: {
                  prefix: "R$ ",
                  decimalScale: 2,
                  fixedDecimalScale: true,
                },
                endAdornment: edit && (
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
