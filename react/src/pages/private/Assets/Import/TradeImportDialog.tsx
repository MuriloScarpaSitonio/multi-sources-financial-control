import { useState, type ReactNode } from "react";
import CloseIcon from "@mui/icons-material/Close";
import Button from "@mui/material/Button";
import CircularProgress from "@mui/material/CircularProgress";
import Dialog from "@mui/material/Dialog";
import DialogActions from "@mui/material/DialogActions";
import DialogContent from "@mui/material/DialogContent";
import DialogTitle from "@mui/material/DialogTitle";
import IconButton from "@mui/material/IconButton";
import Step from "@mui/material/Step";
import StepLabel from "@mui/material/StepLabel";
import Stepper from "@mui/material/Stepper";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { isAxiosError } from "axios";
import { enqueueSnackbar } from "notistack";
import { Colors, getColor } from "../../../../design-system";
import { TRANSACTIONS_QUERY_KEY } from "../../Transactions/consts";
import { useInvalidateAssetsIndicatorsQueries } from "../Indicators/hooks";
import { useInvalidateAssetsReportsQueries } from "../Reports/hooks";
import { GroupBy } from "../Reports/types";
import { ASSETS_QUERY_KEY } from "../Table/consts";
import ImportReport from "./ImportReport";
import type { ImportResponse } from "./types";

type Props = {
  open: boolean;
  onClose: () => void;
  onReset: () => void;
  title: string;
  errorMessage: string;
  canRun: boolean;
  canApply?: boolean;
  renderPreview?: (response: ImportResponse, pending: boolean) => ReactNode;
  onBack?: () => void;
  submit: (dryRun: boolean) => Promise<ImportResponse>;
  children: ReactNode;
};
const STEPS = ["Configurar", "Resultado"];

export default function TradeImportDialog({
  open,
  onClose,
  onReset,
  title,
  errorMessage,
  canRun,
  canApply = true,
  renderPreview,
  onBack,
  submit,
  children,
}: Props) {
  const [report, setReport] = useState<ImportResponse | null>(null);
  const activeStep = report ? 1 : 0;
  const resetState = () => {
    setReport(null);
    onReset();
  };
  const queryClient = useQueryClient();
  const { invalidate: invalidateAssetsReportsQueries } =
    useInvalidateAssetsReportsQueries();
  const { invalidate: invalidateAssetsIndicatorsQueries } =
    useInvalidateAssetsIndicatorsQueries();

  const { mutate, isPending } = useMutation({
    mutationFn: submit,
    onSuccess: async (data, asDryRun) => {
      setReport(data);

      if (asDryRun) {
        enqueueSnackbar("Pré-visualização gerada", { variant: "success" });
        return;
      }
      await Promise.all([
        invalidateAssetsReportsQueries({ group_by: GroupBy.TYPE }),
        invalidateAssetsIndicatorsQueries(),
        queryClient.invalidateQueries({ queryKey: [ASSETS_QUERY_KEY] }),
        queryClient.invalidateQueries({ queryKey: [TRANSACTIONS_QUERY_KEY] }),
      ]);
      enqueueSnackbar("Importação aplicada", { variant: "success" });
    },
    onError: (error) => {
      const data = isAxiosError<{ operation?: string; detail?: string }>(error)
        ? error.response?.data
        : undefined;
      const message =
        data?.operation && data?.detail
          ? `${data.operation}: ${data.detail}`
          : errorMessage;
      enqueueSnackbar(message, { variant: "error" });
    },
  });

  return (
    <Dialog
      open={open}
      onClose={isPending ? undefined : onClose}
      maxWidth="lg"
      fullWidth
      fullScreen
      slotProps={{
        transition: { onExited: resetState },
        paper: {
          sx: {
            backgroundColor: getColor(Colors.neutral600),
            backgroundImage: "none",
          },
        },
      }}
    >
      <DialogTitle
        sx={{ display: "flex", alignItems: "center", gap: 1, pr: 1 }}
      >
        {title}
        <IconButton
          size="small"
          aria-label="Fechar"
          disabled={isPending}
          onClick={onClose}
          sx={{ ml: "auto" }}
        >
          <CloseIcon />
        </IconButton>
      </DialogTitle>
      <DialogContent
        dividers
        sx={activeStep === 0 ? { px: { xs: 1, md: 3 } } : undefined}
      >
        <Stepper
          activeStep={activeStep}
          sx={{
            mb: 3,
            ...(activeStep === 0 && { maxWidth: 1400, mx: "auto" }),
          }}
        >
          {STEPS.map((label) => (
            <Step key={label}>
              <StepLabel>{label}</StepLabel>
            </Step>
          ))}
        </Stepper>

        {activeStep === 0 && (
          <fieldset
            disabled={isPending}
            style={{
              border: 0,
              padding: 0,
              margin: 0,
              minWidth: 0,
              pointerEvents: isPending ? "none" : undefined,
            }}
          >
            {children}
          </fieldset>
        )}
        {report &&
          (report.dry_run && renderPreview ? (
            renderPreview(report, isPending)
          ) : (
            <ImportReport response={report} />
          ))}
      </DialogContent>

      <DialogActions sx={{ px: 3, py: 2 }}>
        {activeStep === 0 && (
          <>
            <Button variant="brand-text" disabled={isPending} onClick={onClose}>
              Cancelar
            </Button>
            <Button
              variant="brand"
              disabled={isPending || !canRun}
              onClick={() => mutate(true)}
            >
              {isPending ? (
                <CircularProgress color="inherit" size={24} />
              ) : (
                "Pré-visualizar"
              )}
            </Button>
          </>
        )}
        {activeStep === 1 &&
          (report?.dry_run ? (
            // Showing a preview: let the user go back and tweak, or commit it.
            <>
              <Button
                variant="brand-text"
                disabled={isPending}
                onClick={() => {
                  onBack?.();
                  setReport(null);
                }}
              >
                Voltar
              </Button>
              <Button
                variant="brand"
                disabled={isPending || !canApply}
                onClick={() => mutate(false)}
              >
                {isPending ? (
                  <CircularProgress color="inherit" size={24} />
                ) : (
                  "Aplicar"
                )}
              </Button>
            </>
          ) : (
            // Already applied.
            <Button variant="brand" disabled={isPending} onClick={onClose}>
              Fechar
            </Button>
          ))}
      </DialogActions>
    </Dialog>
  );
}
