import { useState } from "react";
import Alert from "@mui/material/Alert";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import CloseIcon from "@mui/icons-material/Close";
import IconButton from "@mui/material/IconButton";

import { importInter } from "../api";
import FileDropArea from "../ImportB3/FileDropArea";
import TradeImportDialog from "../ImportB3/TradeImportDialog";

export default function InterImportDrawer({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [invalid, setInvalid] = useState(false);
  const reset = () => {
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
    const fd = new FormData();
    fd.append("file", file);
    fd.append("dry_run", String(dryRun));
    return importInter(fd);
  };
  return (
    <TradeImportDialog
      title="Importar Inter"
      errorMessage="Erro ao importar o PDF do Inter"
      open={open}
      onClose={onClose}
      onReset={reset}
      canRun={!!file}
      submit={submit}
    >
      <Stack spacing={2} maxWidth={850} mx="auto">
        <FileDropArea
          onFiles={handleFiles}
          multiple={false}
          accept=".pdf"
          title="Arraste o PDF do Inter aqui ou clique para selecionar"
          hint="Confirmação de negociação da Inter Securities (.pdf)"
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
