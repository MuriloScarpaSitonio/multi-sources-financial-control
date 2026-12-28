import { useCallback, useRef, useState } from "react";
import CloseIcon from "@mui/icons-material/Close";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Chip from "@mui/material/Chip";
import Dialog from "@mui/material/Dialog";
import DialogActions from "@mui/material/DialogActions";
import DialogContent from "@mui/material/DialogContent";
import DialogTitle from "@mui/material/DialogTitle";
import IconButton from "@mui/material/IconButton";
import LinearProgress from "@mui/material/LinearProgress";
import MenuItem from "@mui/material/MenuItem";
import Stack from "@mui/material/Stack";
import Step from "@mui/material/Step";
import StepLabel from "@mui/material/StepLabel";
import Stepper from "@mui/material/Stepper";
import TextField from "@mui/material/TextField";
import Typography from "@mui/material/Typography";
import { isAxiosError } from "axios";

import { Colors, getColor } from "../../../../design-system";
import FileDropArea from "../../Assets/ImportB3/FileDropArea";
import { useDefaultBankAccount, useInvalidateExpenseQueries } from "../hooks";
import {
  editRows,
  fileLabels,
  importInter,
  invalidField,
  money,
  needsReview,
  startReview,
  totals,
  type Files,
  type Result,
  type Row,
  type Slot,
  type Suggestion,
} from "./logic";
import ReviewRow from "./ReviewRow";

const tabs = ["Despesas", "Revisar", "Ignoradas"];
const slots: Slot[] = ["card", "checking"];

function errorText(data: unknown): string {
  if (typeof data === "string") return data;
  if (data && typeof data === "object")
    return Object.values(data).map(errorText).join(" ");
  return "";
}

function isCard(file: File) {
  return new Promise<boolean>((resolve) => {
    const reader = new FileReader();
    reader.onload = () =>
      resolve(
        /^Data,Lan.amento,Categoria,Tipo,Valor$/i.test(
          String(reader.result)
            .split(/[\r\n]/)[0]
            .replace(/"/g, "")
            .trim(),
        ),
      );
    reader.onerror = () => resolve(false);
    reader.readAsText(file.slice(0, 512));
  });
}

export default function ImportInter({ onClose }: { onClose: () => void }) {
  const { data: defaultAccount, accounts, isLoading } = useDefaultBankAccount();
  const { invalidate } = useInvalidateExpenseQueries();
  const [selected, setSelected] = useState<number>();
  const accountId = selected ?? defaultAccount?.id;
  const [files, setFiles] = useState<Files>({});
  const [rows, setRows] = useState<Row[]>();
  const [result, setResult] = useState<Result>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [tab, setTab] = useState(0);
  const [file, setFile] = useState("");
  const [focused, setFocused] = useState<string>();
  const list = useRef<HTMLDivElement>(null);

  async function handleFiles(input: FileList) {
    const uploads = Array.from(input);
    const next: Files = {};
    const wrong: string[] = [];
    setBusy(true);
    for (const upload of uploads) {
      const name = upload.name.toLowerCase();
      if (name.endsWith(".ofx")) next.checking = upload;
      else if (name.endsWith(".csv") && (await isCard(upload)))
        next.card = upload;
      else wrong.push(upload.name);
    }
    setFiles((prev) => ({ ...prev, ...next }));
    setError(
      wrong.length
        ? "Use o OFX para o extrato e o CSV para a fatura. Arquivos ignorados · " +
            wrong.join(", ")
        : "",
    );
    setBusy(false);
  }

  const included = rows?.filter((r) => r.included) ?? [];
  const { total, future, extra } = totals(included);
  const filtered = rows?.filter((row) => !file || file === row.file) ?? [];
  const possible = filtered.filter((row) => row.match && !row.included);
  const groups = [
    filtered.filter((row) => row.included),
    filtered.filter(needsReview),
    [...possible, ...filtered.filter((row) => !row.match && !row.included)],
  ];
  // Keep the active input mounted while correcting the last issue in a row.
  const visible =
    tab === 1 && focused
      ? filtered.filter(
          (row) => needsReview(row) || (row.included && row.key === focused),
        )
      : groups[tab];

  const edit = useCallback(
    (row: Row, patch: Partial<Row>, copy?: Suggestion) => {
      setRows((prev) => prev && editRows(prev, row, patch, copy));
      setError("");
    },
    [],
  );

  function reveal(row: Row, field?: string) {
    setFile("");
    setTab(invalidField(row) ? 1 : 0);
    requestAnimationFrame(() => {
      const target = Array.from(
        list.current?.querySelectorAll("article") ?? [],
      ).find((el) => el.dataset.row === row.key);
      target?.scrollIntoView?.({ block: "center" });
      const inputs = Array.from(target?.querySelectorAll("input") ?? []);
      (inputs.find((input) => input.name === field) ?? inputs[0])?.focus();
    });
  }

  async function submit() {
    if (!accountId || busy) return;
    setBusy(true);
    setError("");
    try {
      const response = await importInter(
        accountId,
        files,
        rows ? included : undefined,
      );
      if (response.dry_run) {
        setSelected(accountId);
        setRows(response.rows.map(startReview));
        setTab(response.rows.some((row) => row.included) ? 0 : 2);
        setFile("");
      } else {
        setResult(response);
        void invalidate({});
      }
    } catch (e) {
      const data = isAxiosError(e) ? e.response?.data : null;
      const row = rows?.find((r) => r.key === data?.row);
      if (row) {
        const field =
          typeof data.errors === "object"
            ? Object.keys(data.errors)[0]
            : undefined;
        reveal(row, field);
      }
      const detail =
        typeof data === "object" ? errorText(data?.errors ?? data) : "";
      setError(
        (row ? row.original + " · " : "") +
          (detail ||
            "Não foi possível concluir a importação. Tente novamente."),
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      fullScreen
      onClose={busy ? undefined : onClose}
      slotProps={{
        paper: {
          sx: {
            backgroundColor: getColor(Colors.neutral600),
            backgroundImage: "none",
          },
        },
      }}
    >
      <DialogTitle sx={{ display: "flex", alignItems: "center", gap: 1 }}>
        Importar do Inter
        {rows && (
          <Typography variant="body2">
            {accounts.find((a) => a.id === accountId)?.description}
          </Typography>
        )}
        <IconButton
          disabled={busy}
          aria-label="Fechar diálogo"
          onClick={onClose}
          sx={{ ml: "auto" }}
        >
          <CloseIcon />
        </IconButton>
      </DialogTitle>
      {busy && <LinearProgress />}
      {error && (
        <Alert severity="error" onClose={() => setError("")}>
          {error}
        </Alert>
      )}
      <DialogContent dividers sx={{ px: { xs: 1, md: 3 } }}>
        <Box
          sx={{ maxWidth: 1400, mx: "auto" }}
          ref={(node: HTMLDivElement | null) => {
            if (node) node.inert = busy;
          }}
        >
          <Stepper activeStep={result ? 2 : rows ? 1 : 0} sx={{ mb: 3 }}>
            {["Configurar", "Revisar", "Resultado"].map((label) => (
              <Step key={label}>
                <StepLabel>{label}</StepLabel>
              </Step>
            ))}
          </Stepper>
          {result ? (
            <Stack spacing={1} alignItems="center" py={5}>
              <Typography variant="h6">Importação concluída</Typography>
              <Typography>Compras importadas · {result.purchases}</Typography>
              <Typography>
                Parcelas adicionais · {result.additional_installments}
              </Typography>
              <Typography>
                Despesas criadas ·{" "}
                {result.purchases + result.additional_installments}
              </Typography>
              <Typography variant="body2">
                Ignoradas · {result.skipped}
              </Typography>
              {!!result.already_imported && (
                <Typography variant="body2">
                  Já importadas desde a prévia · {result.already_imported}
                </Typography>
              )}
            </Stack>
          ) : !rows ? (
            <Stack spacing={2} maxWidth={850} mx="auto">
              <TextField
                select
                variant="standard"
                label="Conta bancária"
                value={accountId ?? ""}
                onChange={(e) => setSelected(Number(e.target.value))}
                helperText={
                  !isLoading && !accounts.length
                    ? "Cadastre uma conta ativa para importar."
                    : undefined
                }
              >
                {accounts
                  .filter((a) => a.is_active)
                  .map((a) => (
                    <MenuItem key={a.id} value={a.id}>
                      {a.description}
                    </MenuItem>
                  ))}
              </TextField>
              <FileDropArea
                onFiles={handleFiles}
                accept=".csv,.ofx"
                title="Arraste os arquivos do Inter aqui ou clique para selecionar"
                hint="Fatura do cartão (.csv), extrato da conta (.ofx) ou ambos"
              />
              {slots.map(
                (slot) =>
                  files[slot] && (
                    <Stack
                      key={slot}
                      direction="row"
                      spacing={2}
                      alignItems="center"
                    >
                      <Typography variant="caption">
                        {fileLabels[slot]}
                      </Typography>
                      <Typography variant="body2" noWrap flex={1}>
                        {files[slot]?.name}
                      </Typography>
                      <IconButton
                        aria-label={"Remover " + fileLabels[slot]}
                        onClick={() =>
                          setFiles({ ...files, [slot]: undefined })
                        }
                      >
                        <CloseIcon />
                      </IconButton>
                    </Stack>
                  ),
              )}
            </Stack>
          ) : (
            <>
              <Stack
                direction="row"
                flexWrap="wrap"
                alignItems="center"
                gap={1}
                mb={2}
              >
                {tabs.map((name, i) => (
                  <Chip
                    key={name}
                    label={name + " · " + groups[i].length}
                    aria-pressed={tab === i}
                    onClick={() => setTab(i)}
                    sx={
                      tab === i
                        ? {
                            bgcolor: getColor(Colors.brand300),
                            color: getColor(Colors.neutral900),
                          }
                        : {}
                    }
                  />
                ))}
                {files.card && files.checking && (
                  <TextField
                    select
                    label="Arquivo"
                    variant="standard"
                    value={file}
                    onChange={(e) => setFile(e.target.value)}
                    InputLabelProps={{ shrink: true }}
                    SelectProps={{ displayEmpty: true }}
                    sx={{ ml: "auto", minWidth: 150 }}
                  >
                    <MenuItem value="">Todos os arquivos</MenuItem>
                    {slots.map((slot) => (
                      <MenuItem key={slot} value={slot}>
                        {fileLabels[slot]}
                      </MenuItem>
                    ))}
                  </TextField>
                )}
              </Stack>
              <Box
                ref={list}
                onFocus={(e) =>
                  setFocused(e.target.closest("article")?.dataset.row)
                }
                onBlur={() => setFocused(undefined)}
              >
                {visible.map((row) => {
                  const others =
                    row.included && (row.editedName || row.editedCategory)
                      ? included.filter(
                          (other) => other.merchant === row.merchant,
                        )
                      : [];
                  return (
                    <ReviewRow
                      row={row}
                      key={row.key}
                      onEdit={edit}
                      otherNames={
                        row.editedName
                          ? others.filter(
                              (other) => other.description !== row.description,
                            ).length
                          : 0
                      }
                      otherCategories={
                        row.editedCategory
                          ? others.filter(
                              (other) => other.category !== row.category,
                            ).length
                          : 0
                      }
                    />
                  );
                })}
                {!visible.length && (
                  <Typography align="center" py={4}>
                    Nenhum lançamento nesta seleção.
                  </Typography>
                )}
              </Box>
            </>
          )}
        </Box>
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 2, flexWrap: "wrap", gap: 1 }}>
        {result ? (
          <Button variant="brand" onClick={onClose}>
            Fechar
          </Button>
        ) : rows ? (
          <>
            <Box mr="auto">
              <Typography variant="body2" fontWeight={600}>
                {included.length}{" "}
                {included.length === 1 ? "despesa" : "despesas"} ·{" "}
                {money(total)}
              </Typography>
              <Typography variant="caption">
                {extra} parcelas futuras · {money(future)}
              </Typography>
            </Box>
            <Button
              variant="brand-text"
              disabled={busy}
              onClick={() => {
                setRows(undefined);
                setError("");
              }}
            >
              Voltar
            </Button>
            <Button
              variant="brand"
              disabled={busy || !included.length || included.some(invalidField)}
              onClick={submit}
            >
              Aplicar
            </Button>
          </>
        ) : (
          <>
            <Button variant="brand-text" disabled={busy} onClick={onClose}>
              Cancelar
            </Button>
            <Button
              variant="brand"
              disabled={busy || !accountId || !(files.card || files.checking)}
              onClick={submit}
            >
              Pré-visualizar
            </Button>
          </>
        )}
      </DialogActions>
    </Dialog>
  );
}
