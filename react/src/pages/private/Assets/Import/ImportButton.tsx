import { useId, useState } from "react";

import ArrowDropDownIcon from "@mui/icons-material/ArrowDropDown";
import UploadFileIcon from "@mui/icons-material/UploadFile";
import Button from "@mui/material/Button";
import ButtonGroup from "@mui/material/ButtonGroup";
import ListItemText from "@mui/material/ListItemText";
import Menu from "@mui/material/Menu";
import MenuItem from "@mui/material/MenuItem";

import B3ImportDrawer from "../ImportB3";
import InterImportDrawer from "../ImportInter";

type Source = "b3" | "inter";

export default function ImportButton() {
  const menuId = useId();
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const [source, setSource] = useState<Source | null>(null);

  const openImport = (source: Source) => {
    setAnchor(null);
    setSource(source);
  };
  const closeImport = () => setSource(null);

  return (
    <>
      <ButtonGroup size="large" variant="text">
        <Button
          variant="neutral"
          startIcon={<UploadFileIcon />}
          title="Importar arquivos da B3"
          onClick={() => openImport("b3")}
        >
          Importar
        </Button>
        <Button
          variant="neutral"
          aria-label="Escolher origem da importação"
          aria-haspopup="menu"
          aria-controls={anchor ? menuId : undefined}
          aria-expanded={!!anchor}
          onClick={(event) => setAnchor(event.currentTarget)}
          sx={{ px: 0.5 }}
        >
          <ArrowDropDownIcon />
        </Button>
      </ButtonGroup>
      <Menu
        id={menuId}
        anchorEl={anchor}
        open={!!anchor}
        onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: "bottom", horizontal: "right" }}
        transformOrigin={{ vertical: "top", horizontal: "right" }}
      >
        <MenuItem onClick={() => openImport("b3")}>
          <ListItemText primary="B3" secondary="Planilhas (.xlsx)" />
        </MenuItem>
        <MenuItem
          onClick={() => openImport("inter")}
          sx={{ whiteSpace: "normal" }}
        >
          <ListItemText
            primary="Inter Securities · Renda variável EUA"
            secondary="Compras e vendas em USD (.pdf)"
          />
        </MenuItem>
      </Menu>
      <B3ImportDrawer open={source === "b3"} onClose={closeImport} />
      <InterImportDrawer open={source === "inter"} onClose={closeImport} />
    </>
  );
}
