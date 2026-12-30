import { useEffect, useState } from "react";

import CloseIcon from "@mui/icons-material/Close";
import Checkbox from "@mui/material/Checkbox";
import FormControlLabel from "@mui/material/FormControlLabel";
import IconButton from "@mui/material/IconButton";
import Stack from "@mui/material/Stack";
import Switch from "@mui/material/Switch";
import Typography from "@mui/material/Typography";
import { AdapterDateFns } from "@mui/x-date-pickers/AdapterDateFnsV3";
import { DateTimePicker } from "@mui/x-date-pickers/DateTimePicker";
import { LocalizationProvider } from "@mui/x-date-pickers/LocalizationProvider";
import { ptBR } from "date-fns/locale/pt-BR";

import { Colors, getColor } from "../../../../design-system";
import { importB3 } from "../api";
import FileDropArea from "../Import/FileDropArea";
import {
  classifyB3File,
  isCreateMissingEnabled,
  isOperationEnabled,
  parseWorkbookDtFromFilename,
  type B3FileSlot,
  type B3Files,
} from "./logic";
import TradeImportDialog from "../Import/TradeImportDialog";
import type { ImportOperation } from "../Import/types";

const OPERATIONS: { op: ImportOperation; label: string }[] = [
  { op: "negociacoes", label: "Negociações" },
  { op: "renda_fixa", label: "Renda Fixa" },
  { op: "tesouro", label: "Tesouro" },
  { op: "proventos", label: "Proventos" },
];

const SLOT_LABELS: { slot: B3FileSlot; label: string }[] = [
  { slot: "negociacao", label: "Negociação" },
  { slot: "posicao", label: "Posição" },
  { slot: "movimentacao", label: "Movimentação" },
  { slot: "proventos", label: "Proventos" },
];

const EMPTY_FILES: B3Files = {
  negociacao: null,
  posicao: null,
  movimentacao: null,
  proventos: null,
};

const B3ImportDrawer = ({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) => {
  const [files, setFiles] = useState<B3Files>(EMPTY_FILES);
  const [unrecognized, setUnrecognized] = useState<string[]>([]);
  const [selectedOps, setSelectedOps] = useState<ImportOperation[]>([]);
  const [workbookDt, setWorkbookDt] = useState<Date | null>(null);
  const [createMissingAssets, setCreateMissingAssets] = useState(true);
  // When the file set changes, default to every operation those files enable
  // (assume the user wants them all); they can still uncheck before running.
  useEffect(() => {
    setSelectedOps(
      OPERATIONS.map(({ op }) => op).filter((op) =>
        isOperationEnabled(op, files),
      ),
    );
  }, [files]);

  const createMissingEnabled = isCreateMissingEnabled(files, selectedOps);

  // Uncheck "criar ativos ausentes" when it can no longer take effect.
  useEffect(() => {
    if (!createMissingEnabled) setCreateMissingAssets(false);
  }, [createMissingEnabled]);

  const needsWorkbookDt = selectedOps.some(
    (op) => op === "renda_fixa" || op === "tesouro",
  );
  // negociações, renda fixa and tesouro can all create missing assets
  const showCreateMissing = selectedOps.some(
    (op) => op === "negociacoes" || op === "renda_fixa" || op === "tesouro",
  );
  const hasAnyFile = Object.values(files).some(Boolean);

  // Route a batch of dropped/selected files to their slots by filename.
  const handleFiles = (fileList: FileList) => {
    const next: B3Files = { ...files };
    const unknown: string[] = [];
    let posicaoFile: File | null = null;
    Array.from(fileList).forEach((file) => {
      const slot = classifyB3File(file.name);
      if (slot) {
        next[slot] = file;
        if (slot === "posicao") posicaoFile = file;
      } else {
        unknown.push(file.name);
      }
    });
    setFiles(next);
    setUnrecognized(unknown);
    if (posicaoFile) {
      const parsed = parseWorkbookDtFromFilename((posicaoFile as File).name);
      if (parsed) setWorkbookDt(parsed);
    }
  };

  const clearSlot = (slot: B3FileSlot) =>
    setFiles((prev) => ({ ...prev, [slot]: null }));

  // Wipe everything once the dialog has finished closing (avoids a flash of
  // cleared fields during the close animation).
  const resetState = () => {
    setFiles(EMPTY_FILES);
    setUnrecognized([]);
    setSelectedOps([]);
    setWorkbookDt(null);
    setCreateMissingAssets(false);
  };

  const toggleOp = (op: ImportOperation) =>
    setSelectedOps((prev) =>
      prev.includes(op) ? prev.filter((o) => o !== op) : [...prev, op],
    );

  const submit = (asDryRun: boolean) => {
    const fd = new FormData();
    if (files.negociacao) fd.append("negociacao", files.negociacao);
    if (files.posicao) fd.append("posicao", files.posicao);
    if (files.movimentacao) fd.append("movimentacao", files.movimentacao);
    if (files.proventos) fd.append("proventos", files.proventos);
    selectedOps.forEach((op) => fd.append("operations", op));
    fd.append("dry_run", String(asDryRun));
    fd.append("create_missing_assets", String(createMissingAssets));
    if (workbookDt) fd.append("workbook_dt", workbookDt.toISOString());
    return importB3(fd);
  };
  const canRun =
    hasAnyFile &&
    selectedOps.length > 0 &&
    (!needsWorkbookDt || workbookDt !== null);
  return (
    <TradeImportDialog
      open={open}
      onClose={onClose}
      onReset={resetState}
      title="Importar arquivos da B3"
      errorMessage="Erro ao importar arquivos da B3"
      submit={submit}
      canRun={canRun}
    >
      <Stack spacing={2} maxWidth={850} mx="auto">
        <Stack spacing={1}>
          <Typography variant="subtitle2">
            O que você deseja importar?
          </Typography>
          <Stack
            spacing={2}
            direction="row"
            alignItems="center"
            flexWrap="wrap"
            useFlexGap
          >
            {OPERATIONS.map(({ op, label }) => {
              const enabled = isOperationEnabled(op, files);
              return (
                <FormControlLabel
                  key={op}
                  control={
                    <Checkbox
                      checked={selectedOps.includes(op)}
                      disabled={!enabled}
                      onChange={() => toggleOp(op)}
                    />
                  }
                  label={label}
                />
              );
            })}
          </Stack>
        </Stack>

        <Stack spacing={2}>
          <FileDropArea
            onFiles={handleFiles}
            accept=".xlsx"
            title="Arraste os arquivos da B3 aqui ou clique para selecionar"
            hint="negociação, posição, movimentação e/ou proventos (.xlsx)"
          />
          {SLOT_LABELS.map(({ slot, label }) => {
            const file = files[slot];
            return file ? (
              <Stack key={slot} direction="row" spacing={2} alignItems="center">
                <Typography variant="caption">{label}</Typography>
                <Typography variant="body2" noWrap sx={{ flex: 1 }}>
                  {file.name}
                </Typography>
                <IconButton
                  onClick={() => clearSlot(slot)}
                  aria-label={`Remover ${label}`}
                >
                  <CloseIcon />
                </IconButton>
              </Stack>
            ) : null;
          })}
          {unrecognized.length > 0 && (
            <Typography variant="caption" color={getColor(Colors.danger200)}>
              Não reconhecido: {unrecognized.join(", ")}. Esperado
              negociacao-*.xlsx, posicao-*.xlsx, movimentacao-*.xlsx
            </Typography>
          )}
        </Stack>

        {(needsWorkbookDt || showCreateMissing) && (
          <Stack
            direction="row"
            spacing={4}
            alignItems="flex-start"
            flexWrap="wrap"
            useFlexGap
          >
            {needsWorkbookDt && (
              <LocalizationProvider
                dateAdapter={AdapterDateFns}
                adapterLocale={ptBR}
              >
                <DateTimePicker
                  label="Data da posição"
                  value={workbookDt}
                  onChange={(value) => setWorkbookDt(value)}
                  format="dd/MM/yyyy HH:mm:ss"
                  slotProps={{
                    textField: {
                      variant: "standard",
                      required: true,
                      helperText:
                        "Momento da posição (do nome do arquivo). Usada para decidir se o preço atual de Renda Fixa/Tesouro deve ser atualizado.",
                    },
                  }}
                />
              </LocalizationProvider>
            )}
            {showCreateMissing && (
              <Stack>
                <FormControlLabel
                  control={
                    <Switch
                      checked={createMissingAssets}
                      disabled={files.posicao === null}
                      onChange={(e) => setCreateMissingAssets(e.target.checked)}
                    />
                  }
                  label="Criar ativos ausentes"
                />
                {files.posicao === null && (
                  <Typography variant="caption" color="text.secondary">
                    Envie o arquivo de posição para habilitar
                  </Typography>
                )}
              </Stack>
            )}
          </Stack>
        )}
      </Stack>
    </TradeImportDialog>
  );
};
export default B3ImportDrawer;
