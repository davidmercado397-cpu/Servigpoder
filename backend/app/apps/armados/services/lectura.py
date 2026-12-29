"""Lectura de los Excel: control de armamento, contratos activos y exámenes Simetric (.xls o .xlsx).

Todo se procesa en memoria; los archivos no se guardan. Las columnas se buscan por su título.
"""

import re
import unicodedata
from datetime import date, datetime
from io import BytesIO

import xlrd
from fastapi import UploadFile
from openpyxl import load_workbook

from app.core.archivos import leer_xlsx
from app.core.config import get_settings
from app.core.excel import a_fecha, texto
from app.core.respuestas import ApiError

FIRMA_XLS = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


class ErrorArchivo(ValueError):
    pass


def normal(v: object) -> str:
    """Mayúsculas, sin tildes ni espacios sobrantes."""
    t = unicodedata.normalize("NFD", texto(v).upper())
    return re.sub(r"\s+", " ", "".join(c for c in t if unicodedata.category(c) != "Mn")).strip()


def cedula(v: object) -> str:
    """Solo dígitos y sin ceros a la izquierda: '1110495832.0', '0016949634 ' y '16.949.634' quedan comparables."""
    return re.sub(r"\D", "", texto(v)).lstrip("0")


def fecha_o_nada(v: object) -> date | None:
    try:
        return a_fecha(v) if texto(v) else None
    except ValueError:
        return None


async def leer_subida(archivo: UploadFile, xls: bool = False) -> bytes:
    if not (xls and (archivo.filename or "").lower().endswith(".xls")):
        return await leer_xlsx(archivo)
    limite = get_settings().max_upload_mb * 1024 * 1024
    try:
        contenido = await archivo.read(limite + 1)
    finally:
        await archivo.close()
    if len(contenido) > limite:
        raise ApiError(413, f"El archivo supera el tamaño máximo de {get_settings().max_upload_mb} MB")
    if not contenido.startswith(FIRMA_XLS):
        raise ApiError(415, "El archivo no es un Excel .xls válido")
    return contenido


def _hojas(contenido: bytes):
    """Cada hoja como lista de filas con valores de Python (las fechas como datetime)."""
    if contenido.startswith(FIRMA_XLS):
        try:
            libro = xlrd.open_workbook(file_contents=contenido)
        except Exception as e:  # xlrd lanza de todo con un archivo dañado
            raise ErrorArchivo("No se pudo abrir el Excel: está dañado o protegido") from e
        for hoja in libro.sheets():
            filas = []
            for i in range(hoja.nrows):
                fila: list[object] = []
                for c in hoja.row(i):
                    if c.ctype == xlrd.XL_CELL_DATE:
                        try:
                            fila.append(xlrd.xldate_as_datetime(c.value, libro.datemode))
                        except (ValueError, OverflowError):
                            fila.append(None)
                    else:
                        fila.append(None if c.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK, xlrd.XL_CELL_ERROR) else c.value)
                filas.append(fila)
            yield filas
        return
    libro = load_workbook(BytesIO(contenido), read_only=True, data_only=True)
    try:
        for hoja in libro.worksheets:
            hoja.reset_dimensions()
            yield [list(f) for f in hoja.iter_rows(values_only=True)]
    finally:
        libro.close()


def tabla(contenido: bytes, columnas: dict[str, tuple[str, ...]], obligatorias: tuple[str, ...], que: str) -> list[dict[str, object]]:
    """Filas de la primera hoja que tenga los títulos obligatorios. `columnas`: nombre propio → títulos posibles."""
    faltan: list[str] = list(obligatorias)
    for filas in _hojas(contenido):
        for i, fila in enumerate(filas[:15]):
            titulos = {normal(c): j for j, c in reversed(list(enumerate(fila))) if normal(c)}
            indice = {k: next((titulos[t] for t in nombres if t in titulos), None) for k, nombres in columnas.items()}
            sin = [k for k in obligatorias if indice[k] is None]
            if not sin:
                return [{k: (f[j] if j is not None and j < len(f) else None) for k, j in indice.items()} for f in filas[i + 1:]]
            if len(sin) < len(faltan):
                faltan = sin
    titulos_faltan = ", ".join(columnas[k][0].capitalize() for k in faltan)
    raise ErrorArchivo(f"El archivo no parece ser {que}: no se encontró la columna {titulos_faltan}")


def armamento(contenido: bytes) -> list[dict]:
    filas = tabla(contenido, {
        "codigo": ("CODIGO",), "serie": ("SERIE", "NUMERO DE SERIE"), "clase": ("CLASE DE ARMA", "CLASE"), "marca": ("MARCA",),
        "calibre": ("CALIBRE",), "tipo_permiso": ("TIPO DE PERMISO",), "permiso": ("# DE PERMISO", "NUMERO DE PERMISO"),
        "vence_permiso": ("FECHA DE VENCIMIENTO",), "ciudad": ("CIUDAD O MUNICIPIO", "CIUDAD"), "poder": ("PODER",),
        "cliente": ("CLIENTE",), "lugar": ("UBICACION",),
    }, ("serie", "poder", "cliente"), "el control de armamento")
    out: dict[str, dict] = {}
    for f in filas:
        serie = normal(f["serie"])
        if not serie or serie == "PENDIENTE":
            continue
        if serie in out:
            raise ErrorArchivo(f"La serie {serie} está repetida en el archivo")
        out[serie] = {k: re.sub(r"\s+", " ", texto(v)) for k, v in f.items()} | {
            "serie": serie, "vence_permiso": fecha_o_nada(f["vence_permiso"])}
    if not out:
        raise ErrorArchivo("El control de armamento no trae ninguna arma con número de serie")
    return list(out.values())


def contratos(contenido: bytes) -> list[dict]:
    filas = tabla(contenido, {
        "cedula": ("EMPLEADO", "CEDULA", "IDENTIFICACION"), "nombre": ("NOMBRE DEL EMPLEADO", "NOMBRE"),
        "estado": ("DESCRIPCION ESTADO", "ESTADO"), "cargo": ("DESCRIPCION DEL CARGO", "CARGO"),
        "centro": ("DESCRIPCION C.O.", "CIUDAD"), "ingreso": ("FECHA INGRESO",), "hasta": ("FECHA CONTRATO HASTA",),
    }, ("cedula", "nombre", "cargo"), "el listado de contratos activos")
    out: dict[str, dict] = {}
    for f in filas:
        ced = cedula(f["cedula"])
        if not ced or (texto(f["estado"]) and normal(f["estado"]) not in ("ACTIVO", "1")):
            continue
        out[ced] = {"cedula": ced, "nombre": texto(f["nombre"])[:200], "cargo": texto(f["cargo"])[:120], "centro": texto(f["centro"])[:80],
                    "ingreso": fecha_o_nada(f["ingreso"]), "hasta": fecha_o_nada(f["hasta"])}
    if not out:
        raise ErrorArchivo("El archivo no trae ningún contrato activo")
    return list(out.values())


def examenes(contenido: bytes) -> list[dict]:
    """Órdenes de Simetric: las cumplidas traen resultado; las pendientes son citas sin resultado."""
    filas = tabla(contenido, {
        "sede": ("SEDE",), "orden": ("NO ORDEN", "ORDEN"), "cedula": ("NUMERO ID", "CEDULA", "IDENTIFICACION"),
        "nombre": ("NOMBRE COMPLETO", "NOMBRE"), "cita": ("FECHA HORA",), "estado": ("ESTADO",), "resultado": ("RESULTADO",),
        "expedicion": ("FECHA EXP CERT", "FECHA EXPEDICION"), "certificado": ("NO CERTIFICADO", "CERTIFICADO"),
    }, ("cedula", "resultado", "expedicion"), "el listado de exámenes de Simetric")
    out = []
    for f in filas:
        ced = cedula(f["cedula"])
        if not ced:
            continue
        res = normal(f["resultado"])
        out.append({
            "cedula": ced, "nombre": re.sub(r"\s+", " ", texto(f["nombre"]))[:200], "sede": texto(f["sede"])[:120], "orden": texto(f["orden"])[:40],
            "estado": normal(f["estado"]), "resultado": {"APTO": "apto", "NO APTO": "no_apto"}.get(res, ""),
            "cita": fecha_o_nada(f["cita"]), "hora": f["cita"].strftime("%H:%M") if isinstance(f["cita"], datetime) else "",
            "fecha": fecha_o_nada(f["expedicion"]) or fecha_o_nada(f["cita"]), "certificado": texto(f["certificado"])[:40]})
    if not out:
        raise ErrorArchivo("El archivo no trae ninguna persona")
    return out
