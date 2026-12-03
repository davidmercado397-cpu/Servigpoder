"""Excel de la DIAN «documentos recibidos» (portal de facturación, Rp_Doc_…): una fila por documento con el CUFE, el
prefijo y folio, el emisor, los impuestos y el total. No trae los productos: cada factura queda con una sola línea por el
valor sin IVA y el producto sale de lo que se ha usado con el proveedor en World Office (Integrar, 2026-12-03).

Columnas: Tipo de documento, CUFE/CUDE, Folio, Prefijo, Divisa, Forma de Pago, Medio de Pago, Fecha Emisión, Fecha
Recepción, NIT Emisor, Nombre Emisor, NIT Receptor, Nombre Receptor, IVA, ICA, IC, INC, Timbre, INC Bolsas, IN Carbono,
IN Combustibles, IC Datos, ICL, INPP, IBUA, ICUI, Rete IVA, Rete Renta, Rete ICA, Total, Estado, Grupo.
"""

import io
import re
import unicodedata
from datetime import date, datetime

from openpyxl import load_workbook

from app.apps.contabilidad.services import dian

# Impuestos que no son IVA (quedan dentro del valor de la línea: son mayor valor del costo o gasto)
OTROS_IMPUESTOS = ("ica", "ic", "inc", "timbre", "inc bolsas", "in carbono", "in combustibles", "ic datos", "icl", "inpp", "ibua", "icui")
RETENCIONES = {"rete iva": "rete_iva", "rete renta": "rete_fuente", "rete ica": "rete_ica"}
TARIFAS_IVA = (0, 5, 19)


class ExcelDianInvalido(ValueError):
    pass


def _clave(t) -> str:
    t = unicodedata.normalize("NFD", str(t or "").strip().lower())
    return re.sub(r"\s+", " ", "".join(c for c in t if unicodedata.category(c) != "Mn"))


def _num(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    t = str(v or "").strip().replace("$", "").replace(" ", "")
    if not t:
        return 0.0
    if "," in t and "." in t:  # 1.234,56 o 1,234.56
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return 0.0


def _fecha(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    t = str(v or "").strip()[:10]
    for patron in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(t, patron).date()
        except ValueError:
            continue
    return None


def _tipo(texto: str) -> str | None:
    t = _clave(texto)
    if "nota credito" in t:
        return "nota_credito"
    if "nota debito" in t:
        return "nota_debito"
    if "factura" in t or "documento soporte" in t:
        return "factura"
    return None  # eventos, respuestas de aplicación…: no son documentos de compra


def _iva_pct(iva: float, base: float) -> float:
    if iva <= 0 or base <= 0:
        return 0.0
    pct = iva / base * 100
    cercana = min(TARIFAS_IVA, key=lambda x: abs(x - pct))
    return float(cercana) if abs(cercana - pct) <= 0.6 else round(pct, 2)


def leer(contenido: bytes) -> tuple[list[dian.Factura], dict[str, list[str]], int]:
    """Facturas del Excel (solo las recibidas), avisos por CUFE y cuántas filas se ignoraron (emitidas, eventos)."""
    try:
        wb = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001 - cualquier error de lectura es un Excel inválido
        raise ExcelDianInvalido("No se pudo leer el Excel de la DIAN") from e
    filas = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    wb.close()
    inicio = next((i for i, f in enumerate(filas[:15]) if any(_clave(c) == "cufe/cude" for c in f)), None)
    if inicio is None:
        raise ExcelDianInvalido("El archivo no es el Excel de documentos recibidos de la DIAN (no tiene la columna CUFE/CUDE)")
    col = {_clave(c): j for j, c in enumerate(filas[inicio]) if c is not None}
    faltan = [c for c in ("cufe/cude", "folio", "nit emisor", "total") if c not in col]
    if faltan:
        raise ExcelDianInvalido("Al Excel de la DIAN le faltan las columnas: " + ", ".join(faltan))
    fecha_col = next((k for k in col if k.startswith("fecha emisi")), None)

    def v(fila: list, nombre: str):
        j = col.get(nombre)
        return fila[j] if j is not None and j < len(fila) else None

    facturas: list[dian.Factura] = []
    avisos: dict[str, list[str]] = {}
    ignoradas = 0
    vistos: set[str] = set()
    for fila in filas[inicio + 1:]:
        cufe = str(v(fila, "cufe/cude") or "").strip()
        if not cufe:
            continue
        tipo = _tipo(v(fila, "tipo de documento") or "factura")
        grupo = _clave(v(fila, "grupo"))
        if tipo is None or (grupo and grupo != "recibido") or cufe in vistos:
            ignoradas += 1
            continue
        vistos.add(cufe)
        total = round(_num(v(fila, "total")), 2)
        iva = round(_num(v(fila, "iva")), 2)
        otros = {k: round(_num(v(fila, k)), 2) for k in OTROS_IMPUESTOS if _num(v(fila, k))}
        valor = round(total - iva, 2)  # la línea: sin IVA, con los demás impuestos (mayor valor del costo o gasto)
        base_iva = round(valor - sum(otros.values()), 2)
        pct = _iva_pct(iva, base_iva)
        prefijo, numero = dian.limpiar_numero(str(v(fila, "prefijo") or "").strip(), str(v(fila, "folio") or "").strip())
        emisor = dian.solo_nit(str(v(fila, "nit emisor") or ""))
        nombre = str(v(fila, "nombre emisor") or "").strip()
        notas = []
        if otros:
            notas.append("La factura trae otros impuestos que quedan dentro del valor de la línea: "
                         + ", ".join(f"{k.upper()} ${x:,.0f}".replace(",", ".") for k, x in otros.items()))
        if iva and pct not in TARIFAS_IVA:
            notas.append(f"El IVA (${iva:,.0f}) no corresponde a una tarifa de 0, 5 o 19 %: revise el valor".replace(",", "."))
        if notas:
            avisos[cufe] = notas
        facturas.append(dian.Factura(
            cufe=cufe, tipo=tipo, prefijo=prefijo, numero=numero, fecha_emision=_fecha(v(fila, fecha_col)) if fecha_col else None,
            fecha_vencimiento=None, forma_pago=dian.FORMAS_PAGO.get(str(v(fila, "forma de pago") or "1").strip(), "Contado"),
            moneda=str(v(fila, "divisa") or "COP").strip()[:5] or "COP", emisor_nit=emisor, emisor_dv="", emisor_nombre=nombre,
            comprador_nit=dian.solo_nit(str(v(fila, "nit receptor") or "")), comprador_nombre=str(v(fila, "nombre receptor") or "").strip(),
            subtotal=valor, iva=iva, total=total,
            retenciones={r: round(_num(v(fila, k)), 2) for k, r in RETENCIONES.items() if _num(v(fila, k))},
            lineas=[dian.Linea(orden=1, codigo_proveedor="", descripcion=f"Compra a {nombre or emisor} según {prefijo}{numero} "
                                                                     f"(Excel de la DIAN, sin detalle de productos)"[:300],
                               cantidad=1, valor_unitario=valor, subtotal=valor, iva_pct=pct, iva_valor=iva)],
        ))
    return facturas, avisos, ignoradas
