"""Lectura del Excel de colaboradores de Speed (hoja «LISTADO») y de la plantilla de novedades de la quincena.

El archivo se procesa en memoria y no se guarda. Del Listado se toman los datos de trabajo y los valores; la dirección y
el teléfono no se guardan (no hacen falta para liquidar).
"""

import io
import re
import unicodedata
from datetime import date, datetime

import xlsxwriter
from openpyxl import load_workbook


class ListadoInvalido(ValueError):
    pass


def _normal(t) -> str:
    t = "".join(c for c in unicodedata.normalize("NFD", str(t or "").lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _num(v) -> float:
    if v in (None, ""):
        return 0.0
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    t = str(v).replace("$", "").replace(" ", "")
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", t):
        t = t.replace(".", "").replace(",", ".")
    try:
        return round(float(t.replace(",", ".")), 2)
    except ValueError:
        return 0.0


def _cedula(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"\D", "", str(v))


def _fecha(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        for formato in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
            try:
                return datetime.strptime(v.strip(), formato).date()
            except ValueError:
                continue
    return None


def _texto(v, largo: int) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:largo]


# Encabezado normalizado → campo. Los dos «Rodamiento»: el primero es el valor y el segundo la nota de texto.
COLUMNAS = {
    "identificacion": "cedula", "apellidos y nombres": "nombre", "fecha de ingreso": "fecha_ingreso",
    "tipo de contrato": "tipo_contrato", "tipo de nomina": "grupo", "cargo": "cargo", "area": "area", "puesto": "puesto",
    "cliente": "cliente", "tipo de turno": "tipo_turno", "salario": "salario", "auxilio de transporte": "auxilio_listado",
    "horas extras": "horas_extras", "comisiones": "comisiones", "ley 2466": "ley_2466", "bonificaciones": "bonificaciones",
    "rodamiento": "rodamiento", "regla de programacion": "aplica_programacion",
}
OBLIGATORIAS = ("cedula", "nombre", "salario", "aplica_programacion")


def leer_listado(contenido: bytes) -> tuple[list[dict], list[str]]:
    """Empleados del Listado (una fila por cédula) y advertencias."""
    try:
        libro = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    except Exception as e:
        raise ListadoInvalido("No se pudo abrir el Excel") from e
    try:
        hoja = next((h for h in libro.worksheets if _normal(h.title) == "listado"), None)
        if hoja is None:
            raise ListadoInvalido("El Excel no tiene la hoja «LISTADO»")
        filas = list(hoja.iter_rows(values_only=True))
    finally:
        libro.close()

    encabezado = None
    for i, fila in enumerate(filas[:30]):
        if any(_normal(v).startswith("identificacion") for v in fila):
            encabezado = i
            break
    if encabezado is None:
        raise ListadoInvalido("No se encontró la fila de encabezados (la que tiene «Identificación»)")
    columnas: dict[str, int] = {}
    for j, v in enumerate(filas[encabezado]):
        clave = _normal(v)
        campo = next((c for k, c in COLUMNAS.items() if clave == k or clave.startswith(k)), None)
        if campo == "rodamiento" and "rodamiento" in columnas:
            columnas["nota"] = j  # el segundo «Rodamiento» es el texto que explica el auxilio
        elif campo and campo not in columnas:
            columnas[campo] = j
    faltan = [c for c in OBLIGATORIAS if c not in columnas]
    if faltan:
        raise ListadoInvalido("Faltan columnas en el Listado: " + ", ".join(faltan))

    empleados: dict[str, dict] = {}
    advertencias: list[str] = []
    for i, fila in enumerate(filas[encabezado + 1:], start=encabezado + 2):
        def val(campo):
            j = columnas.get(campo)
            return fila[j] if j is not None and j < len(fila) else None

        cedula = _cedula(val("cedula"))
        if not cedula:
            continue  # filas vacías y de totales
        regla = _normal(val("aplica_programacion"))
        if regla not in ("si aplica", "no aplica", "si", "no"):
            advertencias.append(f"Fila {i}: la regla de programación dice «{_texto(val('aplica_programacion'), 30)}»; se tomó «SI APLICA»")
        nota = val("nota")
        e = {
            "cedula": cedula, "nombre": _texto(val("nombre"), 160), "fecha_ingreso": _fecha(val("fecha_ingreso")),
            "tipo_contrato": _texto(val("tipo_contrato"), 40), "grupo": _texto(val("grupo"), 40), "cargo": _texto(val("cargo"), 120),
            "area": _texto(val("area"), 80), "puesto": _texto(val("puesto"), 120), "cliente": _texto(val("cliente"), 160),
            "tipo_turno": _texto(val("tipo_turno"), 120),
            **{c: _num(val(c)) for c in ("salario", "auxilio_listado", "horas_extras", "comisiones", "ley_2466", "bonificaciones", "rodamiento")},
            "nota": "" if nota in (None, 0, "0") else _texto(nota, 300),
            "aplica_programacion": not regla.startswith("no"),
        }
        if not e["salario"]:
            advertencias.append(f"Fila {i} ({cedula}): sin salario")
        if cedula in empleados:
            advertencias.append(f"Fila {i}: la cédula {cedula} está repetida; se tomó la última")
        empleados[cedula] = e
    if not empleados:
        raise ListadoInvalido("El Listado no tiene empleados")
    return list(empleados.values()), advertencias


# --- Plantilla de novedades de la quincena ------------------------------------------------------------------

COLUMNAS_NOVEDAD = [("cedula", "Cédula"), ("nombre", "Nombre"), ("dias_programados", "Días programados"), ("ausencias", "Ausencias"),
                    ("licencias", "Licencias no remuneradas"), ("suspensiones", "Suspensiones"),
                    ("desprogramados", "Renuncia / desprogramado"), ("permisos_remunerados", "Licencias remuneradas"),
                    ("vacaciones", "Vacaciones"), ("incapacidad", "Días de incapacidad"),
                    ("incapacidad_previos", "Días previos de la misma incapacidad"), ("turnos_tad", "Turnos TAD"),
                    ("turnos_tan", "Turnos TAN"), ("observacion", "Observación")]
DIAS_NOVEDAD = ("ausencias", "licencias", "suspensiones", "desprogramados", "permisos_remunerados", "vacaciones", "incapacidad",
                "incapacidad_previos", "turnos_tad", "turnos_tan")


def leer_novedades(contenido: bytes) -> tuple[list[dict], list[str]]:
    try:
        libro = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    except Exception as e:
        raise ListadoInvalido("No se pudo abrir el Excel") from e
    try:
        filas = list(libro.worksheets[0].iter_rows(values_only=True))
    finally:
        libro.close()
    if not filas:
        raise ListadoInvalido("La plantilla está vacía")
    titulos = {_normal(t): c for c, t in COLUMNAS_NOVEDAD}
    columnas = {titulos[_normal(v)]: j for j, v in enumerate(filas[0]) if _normal(v) in titulos}
    if "cedula" not in columnas:
        raise ListadoInvalido("La plantilla no tiene la columna «Cédula»")
    salida, advertencias = [], []
    for i, fila in enumerate(filas[1:], start=2):
        def val(campo):
            j = columnas.get(campo)
            return fila[j] if j is not None and j < len(fila) else None

        cedula = _cedula(val("cedula"))
        if not cedula:
            continue
        # Solo se toman las columnas que trae el archivo (una plantilla vieja no borra lo demás)
        n: dict = {"cedula": cedula}
        if "observacion" in columnas:
            n["observacion"] = _texto(val("observacion"), 300)
        if "dias_programados" in columnas:
            prog = val("dias_programados")
            n["dias_programados"] = None if prog in (None, "") else _num(prog)
        for c in DIAS_NOVEDAD:
            if c not in columnas:
                continue
            n[c] = _num(val(c))
            if n[c] < 0 or n[c] > (31 if c.startswith("turnos") else 15) and c != "incapacidad_previos":
                advertencias.append(f"Fila {i} ({cedula}): {c} = {n[c]:g} fuera de rango; se ignoró la fila")
                break
        else:
            salida.append(n)
    return salida, advertencias


# Encabezados del Listado tal como los trae el Excel de colaboradores (la exportación se puede volver a importar)
ENCABEZADO_LISTADO = ["ITEMS", "Identificacion__", "Apellidos y Nombres_", "Direccion Empleado", "Numero Telefonico", "Fecha de Ingreso",
                      "Tipo de Contrato", "TIPO DE NOMINA", "Cargo", "Área", "Puesto", "Cliente", "Tipo de turno", "Salario",
                      "Auxilio de transporte", "Horas extras", "Comisiones", "Ley 2466", "Bonificaciones", "Rodamiento", "Rodamiento",
                      "regla de programacion?"]


def excel_listado(empleados: list, empresa: str = "SPEED SECURITY LTDA") -> bytes:
    """El Listado de empleados en el mismo formato en que se importa (hoja LISTADO, encabezados en la fila 5).
    La dirección y el teléfono van vacíos porque la plataforma no los guarda."""
    buf = io.BytesIO()
    libro = xlsxwriter.Workbook(buf, {"in_memory": True})
    hoja = libro.add_worksheet("LISTADO")
    titulo = libro.add_format({"bold": True, "font_size": 12})
    negrita = libro.add_format({"bold": True, "bg_color": "#D9E1F2", "border": 1, "text_wrap": True, "valign": "vcenter"})
    fecha = libro.add_format({"num_format": "dd/mm/yyyy"})
    plata = libro.add_format({"num_format": "#,##0"})
    cedula = libro.add_format({"num_format": "0"})
    hoja.write(0, 1, empresa, titulo)
    hoja.write(1, 1, f"LISTADO DE COLABORADORES · {date.today().strftime('%d/%m/%Y')}")
    hoja.write(3, 13, "Salarial", negrita)
    hoja.write_row(4, 0, ENCABEZADO_LISTADO, negrita)
    totales = [0.0] * 7
    for i, e in enumerate(empleados, start=5):
        hoja.write_number(i, 0, i - 4)
        if str(e.cedula).isdigit():
            hoja.write_number(i, 1, int(e.cedula), cedula)
        else:
            hoja.write_string(i, 1, str(e.cedula))
        hoja.write_string(i, 2, e.nombre or "")
        if e.fecha_ingreso:
            hoja.write_datetime(i, 5, datetime(e.fecha_ingreso.year, e.fecha_ingreso.month, e.fecha_ingreso.day), fecha)
        hoja.write_row(i, 6, [e.tipo_contrato or "", e.grupo or "", e.cargo or "", e.area or "", e.puesto or "", e.cliente or "",
                              e.tipo_turno or ""])
        valores = [float(getattr(e, c) or 0) for c in ("salario", "auxilio_listado", "horas_extras", "comisiones", "ley_2466",
                                                         "bonificaciones", "rodamiento")]
        for j, v in enumerate(valores):
            hoja.write_number(i, 13 + j, v, plata)
            totales[j] += v
        hoja.write_string(i, 20, e.nota or "")
        hoja.write_string(i, 21, "SI APLICA" if e.aplica_programacion else "NO APLICA")
    fila_total = 5 + len(empleados)
    for j, v in enumerate(totales):
        hoja.write_number(fila_total, 13 + j, v, plata)
    for col, ancho in enumerate((7, 14, 38, 18, 14, 13, 14, 14, 22, 16, 30, 34, 22, 13, 13, 13, 12, 11, 13, 12, 40, 14)):
        hoja.set_column(col, col, ancho)
    hoja.freeze_panes(5, 3)
    hoja.autofilter(4, 0, fila_total - 1, len(ENCABEZADO_LISTADO) - 1)
    libro.close()
    return buf.getvalue()
