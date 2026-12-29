import { useEffect, useState } from "react";
import Alert from "@mui/material/Alert";
import Button from "@mui/material/Button";
import LinearProgress from "@mui/material/LinearProgress";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import CloseIcon from "@mui/icons-material/Close";
import IconButton from "@mui/material/IconButton";

import { importInter } from "../api";
import FileDropArea from "../Import/FileDropArea";
import ImportReport from "../Import/ImportReport";
import TradeImportDialog from "../Import/TradeImportDialog";
import type { ImportResponse } from "../Import/types";
import RateEditor from "./RateEditor";
import { type RateEdits, validRate } from "./rates";

function submitPdf(file: File, dryRun: boolean, edits: RateEdits) {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("dry_run", String(dryRun));
  const overrides = Object.entries(edits).map(([id, rate]) => ({
    fill_id: Number(id),
    rate: Number(rate).toFixed(2),
  }));
  if (overrides.length) fd.append("rate_overrides", JSON.stringify(overrides));
  return importInter(fd);
}

export default function InterImportDrawer({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [invalid, setInvalid] = useState(false);
  const [edits, setEdits] = useState<RateEdits>({});
  const [review, setReview] = useState<ImportResponse | "error" | null>(null);
  const edited = Object.keys(edits).length > 0;
  const valid = Object.values(edits).every(validRate);
  const changeRates = (next: RateEdits) => {
    setReview(null);
    setEdits(next);
  };
  // Refresh the whole preview because a missing quote can become a valid trade.
  useEffect(() => {
    if (!file || !edited || !valid) return;
    let active = true;
    const timer = setTimeout(async () => {
      try {
        const result = await submitPdf(file, true, edits);
        if (active) setReview(result);
      } catch {
        if (active) setReview("error");
      }
    }, 350);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [file, edits, edited, valid]);
  const reset = () => {
    changeRates({});
    setFile(null);
    setInvalid(false);
  };
  const handleFiles = (files: FileList) => {
    const valid = files.length === 1 && /\.pdf$/i.test(files[0].name);
    setFile(valid ? files[0] : null);
    setInvalid(!valid);
  };
  const submit = (dryRun: boolean) => {
    if (!file) throw new Error("Selecione o PDF do Inter.");
    return submitPdf(file, dryRun, edits);
  };
  return (
    <TradeImportDialog
      title="Importar renda variável dos EUA · Inter Securities"
      errorMessage="Erro ao importar o PDF do Inter"
      open={open}
      onClose={onClose}
      onReset={reset}
      onBack={() => changeRates({})}
      canRun={!!file}
      canApply={!edited || (!!review && review !== "error")}
      renderPreview={(initial, pending) => (
        <>
          {review === "error" ? (
            <Alert
              severity="error"
              action={
                <Button onClick={() => changeRates({ ...edits })}>
                  Tentar novamente
                </Button>
              }
            >
              Não foi possível atualizar a pré-visualização.
            </Alert>
          ) : edited && valid && !review ? (
            <LinearProgress aria-label="Atualizando pré-visualização" />
          ) : null}
          <ImportReport
            response={review && review !== "error" ? review : initial}
            renderRate={(entry) => (
              <RateEditor
                entry={entry}
                disabled={pending}
                edits={edits}
                onChange={changeRates}
              />
            )}
          />
        </>
      )}
      submit={submit}
    >
      <Stack spacing={2} maxWidth={850} mx="auto">
        <FileDropArea
          onFiles={handleFiles}
          multiple={false}
          accept=".pdf"
          title="Arraste a confirmação de negociação (.pdf) aqui ou clique para selecionar"
          hint="Compras e vendas de ativos já cadastrados em USD"
        />
        {invalid && (
          <Alert severity="error">Selecione um único PDF do Inter.</Alert>
        )}
        {file && (
          <Stack direction="row" alignItems="center" spacing={2}>
            <Typography variant="body2" noWrap sx={{ flex: 1 }}>
              {file.name}
            </Typography>
            <IconButton aria-label="Remover PDF" onClick={reset}>
              <CloseIcon />
            </IconButton>
          </Stack>
        )}
      </Stack>
    </TradeImportDialog>
  );
}
