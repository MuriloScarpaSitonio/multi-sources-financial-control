import { memo, useContext } from "react";
import { addMonths, format, parseISO } from "date-fns";
import CloseIcon from "@mui/icons-material/Close";
import DoneAllIcon from "@mui/icons-material/DoneAll";
import RestoreIcon from "@mui/icons-material/Restore";
import Autocomplete from "@mui/material/Autocomplete";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import IconButton from "@mui/material/IconButton";
import InputAdornment from "@mui/material/InputAdornment";
import Stack from "@mui/material/Stack";
import TextField from "@mui/material/TextField";
import Tooltip from "@mui/material/Tooltip";
import Typography from "@mui/material/Typography";

import { Colors, getColor } from "../../../../design-system";
import { NumericFormat } from "react-number-format";
import AmountCalculator from "../../../../design-system/components/forms/AmountCalculator";
import { ExpensesContext } from "../context";
import { cents, fileLabels, money, type Row, type Suggestion } from "./logic";

const day = (iso: string) => format(parseISO(iso), "dd/MM/yyyy");

function Amount({
  row,
  change,
}: {
  row: Row;
  change: (value: Row["value"]) => void;
}) {
  const original = Number(row.amount);
  const share = cents(row.value);
  return (
    <Box>
      <Stack direction="row" alignItems="center" gap={0.5}>
        <NumericFormat
          customInput={TextField}
          name="value"
          label="Valor"
          variant="standard"
          fullWidth
          value={row.value}
          error={!share}
          onValueChange={(values, info) => {
            if (info.source === "event") change(values.floatValue ?? "");
          }}
          prefix="R$ "
          decimalSeparator=","
          thousandSeparator="."
          decimalScale={2}
          fixedDecimalScale
          allowNegative={false}
          InputProps={{
            endAdornment: (
              <InputAdornment position="end">
                <AmountCalculator value={row.value} onApply={change} />
              </InputAdornment>
            ),
          }}
          InputLabelProps={{ shrink: true }}
        />
        {cents(original) !== share && (
          <IconButton
            size="small"
            sx={{ mt: 2 }}
            aria-label="Restaurar valor original"
            title="Restaurar valor original"
            onClick={() => change(original)}
          >
            <RestoreIcon fontSize="small" />
          </IconButton>
        )}
      </Stack>
      {!share ? (
        <Typography variant="caption" color="error">
          Informe um valor positivo
        </Typography>
      ) : row.number > 1 ? (
        <Typography variant="caption">Somente esta parcela</Typography>
      ) : (
        row.count > 1 && (
          <Box
            component="details"
            sx={{
              mt: 0.75,
              typography: "caption",
              "& summary": {
                cursor: "pointer",
                color: getColor(Colors.brand300),
              },
            }}
          >
            <summary>
              {row.count} × {money(share / 100)} · total{" "}
              {money((row.count * share) / 100)}
            </summary>
            {Array.from({ length: row.count }, (_, i) => (
              <div key={i}>
                {format(addMonths(parseISO(row.date), i), "dd/MM/yyyy")} ·{" "}
                {money(share / 100)}
              </div>
            ))}
          </Box>
        )
      )}
    </Box>
  );
}

type Props = {
  row: Row;
  otherNames: number;
  otherCategories: number;
  onEdit: (row: Row, patch: Partial<Row>, copy?: Suggestion) => void;
};

const ReviewRow = memo(function ReviewRow({
  row,
  otherNames,
  otherCategories,
  onEdit,
}: Props) {
  const { categories, sources } = useContext(ExpensesContext);
  const edit = (patch: Partial<Row>) => onEdit(row, patch);
  const suggestion = (field: Suggestion) => {
    const warn = row.review.includes(field);
    const missing = !row[field].trim();
    return {
      error: missing,
      helperText: missing
        ? "Obrigatório"
        : warn
          ? "Revisar sugestão"
          : undefined,
      sx: warn
        ? {
            "& .MuiFormHelperText-root": { color: "warning.light" },
            "& .MuiInput-root:before": { borderColor: "warning.light" },
          }
        : undefined,
    };
  };
  const copyAction = (field: Suggestion, count: number) => {
    if (!count || !row[field].trim()) return null;
    const target =
      count === 1 ? "à outra despesa" : `às outras ${count} despesas`;
    const label = field === "category" ? "categoria" : "nome";
    return (
      <InputAdornment position="end" sx={{ ml: 0.5 }}>
        <Tooltip title={`Aplicar ${target} deste estabelecimento`}>
          <IconButton
            size="small"
            aria-label={`Aplicar ${label} ${target} deste estabelecimento`}
            sx={{ color: getColor(Colors.neutral300) }}
            onMouseDown={(event) => event.preventDefault()}
            onClick={(event) => {
              event.stopPropagation();
              onEdit(row, { [field]: row[field] }, field);
            }}
          >
            <DoneAllIcon sx={{ fontSize: 16 }} />
          </IconButton>
        </Tooltip>
      </InputAdornment>
    );
  };
  const selector = (field: "category" | "source") => (
    <Autocomplete
      size="small"
      options={(field === "category" ? categories : sources).results.map(
        (option) => option.name,
      )}
      value={row[field] || null}
      onChange={(_, value) => edit({ [field]: value ?? "" })}
      noOptionsText="Nenhuma opção"
      renderInput={(params) => (
        <TextField
          {...params}
          InputProps={{
            ...params.InputProps,
            endAdornment: (
              <>
                {field === "category" && copyAction(field, otherCategories)}
                {params.InputProps.endAdornment}
              </>
            ),
          }}
          name={field}
          label={field === "category" ? "Categoria" : "Fonte"}
          variant="standard"
          {...(field === "category"
            ? suggestion(field)
            : {
                error: !row.source,
                helperText: !row.source ? "Obrigatório" : undefined,
              })}
        />
      )}
    />
  );
  return (
    <Box
      component="article"
      aria-label={row.original}
      data-row={row.key}
      sx={{
        display: "grid",
        alignItems: "start",
        gap: { xs: 1.5, md: 2.5 },
        py: 2,
        px: 1.5,
        borderBottom: 1,
        borderColor: getColor(Colors.neutral400),
        gridTemplateColumns: {
          xs: "minmax(0,1fr) auto",
          md: row.included
            ? "minmax(0,1.35fr) minmax(0,1fr) minmax(0,1fr) minmax(252px,1.42fr) 36px"
            : "minmax(0,1.35fr) 2fr auto",
        },
        "& > *": { minWidth: 0 },
        "& > :not(:last-child)": { gridColumn: { xs: 1, md: "auto" } },
        "& > :last-child": { gridColumn: "-2", gridRow: 1 },
      }}
    >
      <Box sx={{ overflowWrap: "anywhere" }}>
        <Typography variant="body2">{row.original}</Typography>
        <Typography
          component="div"
          variant="caption"
          color={getColor(Colors.neutral300)}
        >
          {day(row.original_date)} · {fileLabels[row.file]}
          {row.source && !row.chooseSource && " · " + row.source}
          {row.count > 1 && " · " + row.number + "/" + row.count}
        </Typography>
        <Typography variant="body2" fontWeight={600}>
          {money(Number(row.amount))}
        </Typography>
        {row.included && row.number > 1 && (
          <TextField
            name="date"
            type="date"
            variant="standard"
            label="Data da parcela"
            value={row.date}
            error={!row.date}
            onChange={(e) => edit({ date: e.target.value })}
            InputLabelProps={{ shrink: true }}
          />
        )}
      </Box>
      {row.included ? (
        <>
          <Box>
            <TextField
              fullWidth
              name="description"
              label="Descrição"
              variant="standard"
              inputProps={{ maxLength: 300 }}
              InputProps={{
                endAdornment: copyAction("description", otherNames),
              }}
              value={row.description}
              onChange={(e) => edit({ description: e.target.value })}
              {...suggestion("description")}
            />
          </Box>
          <Box>
            {selector("category")}
            {row.chooseSource && selector("source")}
          </Box>
          <Amount row={row} change={(value) => edit({ value })} />
          <IconButton
            size="small"
            sx={{ mt: { md: 2 }, width: 32, height: 32 }}
            aria-label="Ignorar"
            title="Ignorar"
            onClick={() => edit({ included: false })}
          >
            <CloseIcon fontSize="small" />
          </IconButton>
        </>
      ) : (
        <>
          <Box>
            <Typography
              variant="body2"
              color={row.match ? "warning.light" : getColor(Colors.neutral300)}
            >
              {row.reason || "Ignorada"}
              {row.match?.half && " · metade do valor"}
              {row.match?.paired_with && " · duas compras juntas"}
            </Typography>
            {row.match && (
              <>
                {row.match.paired_with && (
                  <Typography variant="body2">
                    {money(Number(row.amount))} +{" "}
                    {money(Number(row.match.paired_with.amount))} de{" "}
                    {day(row.match.paired_with.date)}
                  </Typography>
                )}
                <Typography variant="body2" sx={{ overflowWrap: "anywhere" }}>
                  {row.match.description} · {money(Number(row.match.total))}
                  {row.match.installments > 1 &&
                    " em " + row.match.installments + " parcelas"}
                </Typography>
                <Typography
                  variant="caption"
                  color={getColor(Colors.neutral300)}
                >
                  {day(row.match.date)} · {row.match.source} ·{" "}
                  {row.match.category}
                </Typography>
              </>
            )}
          </Box>
          <Box>
            {row.editable && (
              <Button
                variant="brand-text"
                onClick={() => edit({ included: true })}
              >
                Incluir
              </Button>
            )}
          </Box>
        </>
      )}
    </Box>
  );
});
export default ReviewRow;
