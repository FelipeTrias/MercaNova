"""Tests de validación del loader del Excel con archivos chicos generados en tmp_path."""

from pathlib import Path

import openpyxl
import pytest

from app.seed.loader import REQUIRED_COLUMNS, ProductLoadError, load_catalog
from tests.conftest import DATASET_PATH


def _copy_dataset(tmp_path: Path, mutate) -> Path:  # type: ignore[no-untyped-def]
    """Copia el Excel real aplicándole una modificación."""
    workbook = openpyxl.load_workbook(DATASET_PATH)
    mutate(workbook)
    target = tmp_path / "dataset.xlsx"
    workbook.save(target)
    return target


def test_load_catalog_falla_si_no_existe_el_archivo(tmp_path: Path) -> None:
    with pytest.raises(ProductLoadError, match="No se encontró el dataset"):
        load_catalog(tmp_path / "no-existe.xlsx")


def test_load_catalog_falla_si_falta_una_hoja(tmp_path: Path) -> None:
    path = _copy_dataset(tmp_path, lambda wb: wb.remove(wb["Pricing"]))

    with pytest.raises(ProductLoadError, match="Falta la hoja 'Pricing'"):
        load_catalog(path)


def test_load_catalog_falla_si_falta_una_columna(tmp_path: Path) -> None:
    def drop_column(wb: openpyxl.Workbook) -> None:
        wb["Products"].delete_cols(REQUIRED_COLUMNS["Products"].index("active") + 1)

    path = _copy_dataset(tmp_path, drop_column)

    with pytest.raises(ProductLoadError, match="le faltan las columnas: active"):
        load_catalog(path)


def test_load_catalog_informa_la_fila_invalida(tmp_path: Path) -> None:
    def break_price(wb: openpyxl.Workbook) -> None:
        wb["Pricing"]["D5"] = -10  # current_price negativo en la fila 5

    path = _copy_dataset(tmp_path, break_price)

    with pytest.raises(ProductLoadError, match="Fila 5 inválida en la hoja 'Pricing'"):
        load_catalog(path)


def test_load_catalog_detecta_ids_duplicados(tmp_path: Path) -> None:
    def duplicate(wb: openpyxl.Workbook) -> None:
        sheet = wb["Warehouses"]
        sheet["A3"] = sheet["A2"].value

    path = _copy_dataset(tmp_path, duplicate)

    with pytest.raises(ProductLoadError, match="Clave duplicada en la hoja 'Warehouses'"):
        load_catalog(path)


def test_load_catalog_detecta_referencias_rotas(tmp_path: Path) -> None:
    def orphan(wb: openpyxl.Workbook) -> None:
        wb["Inventory"]["A2"] = "MN-XXX-9999"

    path = _copy_dataset(tmp_path, orphan)

    with pytest.raises(ProductLoadError, match="MN-XXX-9999"):
        load_catalog(path)


def test_load_catalog_detecta_inventario_inconsistente(tmp_path: Path) -> None:
    def inconsistent(wb: openpyxl.Workbook) -> None:
        wb["Inventory"]["E2"] = wb["Inventory"]["E2"].value + 1  # available_qty != on_hand - reserved

    path = _copy_dataset(tmp_path, inconsistent)

    with pytest.raises(ProductLoadError, match="Inventario inconsistente"):
        load_catalog(path)
