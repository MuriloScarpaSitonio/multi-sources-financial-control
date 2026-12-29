import {
  useState,
  type Dispatch,
  type MouseEvent,
  type SetStateAction,
} from "react";

import Button from "@mui/material/Button";
import Grid from "@mui/material/Grid";
import IconButton from "@mui/material/IconButton";
import Menu from "@mui/material/Menu";
import OutlinedInput from "@mui/material/OutlinedInput";
import Stack from "@mui/material/Stack";
import AddIcon from "@mui/icons-material/Add";
import FilterListIcon from "@mui/icons-material/FilterList";
import MoreVertIcon from "@mui/icons-material/MoreVert";
import SearchIcon from "@mui/icons-material/Search";
import UploadFileIcon from "@mui/icons-material/UploadFile";

import {
  type MRT_PaginationState as PaginationState,
  type MRT_TableInstance as DataTable,
  type MRT_RowData as Row,
} from "material-react-table";

import { Colors, getColor } from "../../../../../design-system";
import FilterIndicators from "../../../../../components/FilterIndicators";
import FiltersMenu from "./FiltersMenu";
import {
  ShowHideColumnsMenuItem,
  ToggleDensityMenuItem,
  ToggleFullScreenMenuItem,
} from "../../../../Datatable/components";
import {
  SimulateTransactionMenuItem,
  SimulateTransactionDrawer,
} from "./SimulateTransactionMenuItem";
import { Filters } from "../types";
import { assetsFilterConfig } from "../../filterConfig";
import NewTransactionDrawer from "../../../Transactions/components/NewTransactionDrawer";
import CreateOrEditIncomeDrawer from "../../../Incomes/components/CreateOrEditIncomeDrawer";
import { SearchBar } from "../../../components";
import InterImportDrawer from "../../ImportInter";
import B3ImportDrawer from "../../ImportB3";

const TopToolBarExtraActionsMenu = ({ table }: { table: DataTable<Row> }) => {
  const [anchorEl, setAnchorEl] = useState<null | HTMLElement>(null);
  const [openDrawer, setOpenDrawer] = useState(false);

  const open = Boolean(anchorEl);

  const onClose = () => setAnchorEl(null);
  return (
    <>
      <IconButton
        onClick={(event: MouseEvent<HTMLElement>) =>
          setAnchorEl(event.currentTarget)
        }
      >
        <MoreVertIcon />
      </IconButton>
      <Menu anchorEl={anchorEl} open={open} onClose={onClose}>
        <SimulateTransactionMenuItem
          onClick={() => {
            setOpenDrawer(true);
            onClose();
          }}
        />
        <ShowHideColumnsMenuItem table={table} />
        <ToggleDensityMenuItem table={table} />
        <ToggleFullScreenMenuItem table={table} />
      </Menu>
      <SimulateTransactionDrawer
        open={openDrawer}
        onClose={() => setOpenDrawer(false)}
      />
    </>
  );
};

const TopToolBar = ({
  table,
  search,
  setSearch,
  setPagination,
  filters,
  setFilters,
  defaultFilters,
}: {
  table: DataTable<Row>;
  search: string;
  setSearch: Dispatch<SetStateAction<string>>;
  setPagination: Dispatch<SetStateAction<PaginationState>>;
  filters: Filters;
  setFilters: Dispatch<SetStateAction<Filters>>;
  defaultFilters: Filters;
}) => {
  const [anchorEl, setAnchorEl] = useState<null | HTMLElement>(null);
  const [openTransactionDrawer, setOpenTransactionDrawer] = useState(false);
  const [openIncomeDrawer, setOpenIncomeDrawer] = useState(false);
  const [openInterImportDrawer, setOpenInterImportDrawer] = useState(false);
  const [openB3ImportDrawer, setOpenB3ImportDrawer] = useState(false);

  return (
    <>
      <Grid
        container
        spacing={2}
        padding={2}
        sx={{
          backgroundColor: getColor(Colors.neutral900),
        }}
      >
        <Grid item xs={12} lg={4}>
          <SearchBar
            search={search}
            placeholder="Pesquisar por código"
            setSearch={setSearch}
            setPagination={setPagination}
          />
        </Grid>
        <Grid container item xs={12} lg={8} justifyContent="flex-end">
          <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
            <Button
              startIcon={<AddIcon />}
              size="large"
              variant="brand"
              onClick={() => setOpenIncomeDrawer(true)}
            >
              Rendimento
            </Button>
            <Button
              startIcon={<AddIcon />}
              size="large"
              variant="brand"
              onClick={() => setOpenTransactionDrawer(true)}
            >
              Transação
            </Button>
            <Button
              variant="neutral"
              startIcon={<UploadFileIcon />}
              size="large"
              onClick={() => setOpenB3ImportDrawer(true)}
            >
              Importar B3
            </Button>
            <Button
              variant="neutral"
              startIcon={<UploadFileIcon />}
              size="large"
              onClick={() => setOpenInterImportDrawer(true)}
            >
              Importar Inter
            </Button>
            <Button
              variant="neutral"
              startIcon={<FilterListIcon />}
              onClick={(e) => setAnchorEl(e.currentTarget)}
            >
              Filtrar
            </Button>
            <TopToolBarExtraActionsMenu table={table} />
          </Stack>
        </Grid>
      </Grid>
      <FilterIndicators
        filters={filters}
        setFilters={setFilters}
        defaultFilters={defaultFilters}
        fieldConfigs={assetsFilterConfig}
      />
      <FiltersMenu
        open={Boolean(anchorEl)}
        onClose={() => setAnchorEl(null)}
        anchorEl={anchorEl}
        filters={filters}
        setFilters={setFilters}
      />
      <NewTransactionDrawer
        open={openTransactionDrawer}
        onClose={() => setOpenTransactionDrawer(false)}
        variant="asset"
      />
      <CreateOrEditIncomeDrawer
        open={openIncomeDrawer}
        onClose={() => setOpenIncomeDrawer(false)}
        variant="asset"
      />
      <InterImportDrawer
        open={openInterImportDrawer}
        onClose={() => setOpenInterImportDrawer(false)}
      />
      <B3ImportDrawer
        open={openB3ImportDrawer}
        onClose={() => setOpenB3ImportDrawer(false)}
      />
    </>
  );
};

export default TopToolBar;
