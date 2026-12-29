import { useState } from "react";

import UploadFileIcon from "@mui/icons-material/UploadFile";
import Box from "@mui/material/Box";
import Typography from "@mui/material/Typography";

import { Colors, getColor } from "../../../../design-system";

const FileDropArea = ({
  onFiles,
  multiple = true,
  accept = ".xlsx",
  title = "Arraste os arquivos da B3 aqui ou clique para selecionar",
  hint = "negociação, posição, movimentação e/ou proventos (.xlsx)",
}: {
  onFiles: (files: FileList) => void;
  multiple?: boolean;
  accept?: string;
  title?: string;
  hint?: string;
}) => {
  const [dragActive, setDragActive] = useState(false);

  return (
    <Box
      component="label"
      onDragOver={(e) => {
        e.preventDefault();
        setDragActive(true);
      }}
      onDragLeave={() => setDragActive(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragActive(false);
        if (e.dataTransfer.files.length) onFiles(e.dataTransfer.files);
      }}
      sx={{
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        gap: 1,
        p: 3,
        minHeight: 280,
        borderRadius: 2,
        cursor: "pointer",
        textAlign: "center",
        border: `1px dashed ${getColor(dragActive ? Colors.brand : Colors.neutral400)}`,
        backgroundColor: getColor(Colors.neutral700),
      }}
    >
      <input
        type="file"
        accept={accept}
        multiple={multiple}
        hidden
        onChange={(e) => {
          if (e.target.files?.length) onFiles(e.target.files);
          e.target.value = ""; // allow re-selecting the same files
        }}
      />
      <UploadFileIcon sx={{ fontSize: 48 }} />
      <Typography variant="body2">{title}</Typography>
      <Typography variant="caption" color={getColor(Colors.neutral300)}>
        {hint}
      </Typography>
    </Box>
  );
};

export default FileDropArea;
