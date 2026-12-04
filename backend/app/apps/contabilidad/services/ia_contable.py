"""La IA en Contabilidad: propone el producto (cuenta), el centro de costos y las notas de cada factura, y lee las
facturas que llegan solo en PDF o escaneadas (sin XML). Los documentos no se guardan."""

import base64
import json
import logging
import re
from datetime import date, timedelta

from app.apps.contabilidad.services.dian import Factura, FacturaInvalida, Linea, solo_nit
from app.core import ia

log = logging.getLogger("app.contabilidad")

INSTRUCCIONES_PROPONER = """Eres el agente contable de la empresa: un contador público colombiano experto en causación de
facturas de compra y documentos soporte (PUC del Decreto 2650 de 1993, NIIF para pymes, IVA descontable o mayor valor del
costo, retenciones en la fuente, IVA e ICA, intereses, multas, fletes, descuentos, anticipos y gastos no deducibles).

LAS REGLAS DE LA EMPRESA MANDAN: si una regla de la lista REGLAS DE LA EMPRESA aplica, úsala aunque la norma general o la
costumbre digan otra cosa (p. ej. si la regla dice que los intereses de mora van al costo o al gasto, no los lleves a la
cuenta de intereses de mora). Si dos reglas chocan, usa la más específica. Si ninguna aplica, usa tu criterio contable.

Para registrar una factura de compra en World Office propones, para CADA producto de la factura:
- "producto": el código del CATÁLOGO DE CUENTAS que corresponde al gasto, costo o activo (usa solo códigos del catálogo);
- "centro_costos": uno de los CENTROS DE COSTOS (exacto);
- "nota": una nota corta en minúsculas de lo que se compró (p. ej. "compra de vuelos").
Y para la factura, "nota": una nota corta en MAYÚSCULAS (p. ej. "COMPRA DE VUELO").
Antes de escoger la cuenta, identifica QUÉ es cada producto aunque la descripción traiga marcas, modelos o referencias:
p. ej. «RICOH MPC 4503», «KYOCERA», «HP LaserJet», «EPSON» son impresoras o fotocopiadoras, así que tóner, cilindro, cuchilla
de limpieza, rodillo y unidad de imagen son insumos de impresión y fotocopiado (útiles, papelería y fotocopias o insumos de
mantenimiento de equipo de oficina, según las opciones del proveedor y las reglas de la empresa). Haz lo mismo con repuestos
de vehículos, de radios, de cámaras, etc.: primero qué es y para qué sirve, después la cuenta.
Si el HISTORIAL muestra cómo se registró antes este proveedor, síguelo salvo que el producto sea claramente distinto.
OPCIONES DE ESTE PROVEEDOR EN WORLD OFFICE son los productos (cuentas) con que contabilidad lo ha registrado, los más usados
primero: elige entre ellos el que corresponda a cada producto de la factura; usa otra cuenta solo si claramente no encaja.
Los EJEMPLOS DE OTROS PROVEEDORES muestran cómo se contabilizaron conceptos parecidos: úsalos como referencia.
Si dudas, escoge lo más probable y explícalo en "dudas". En "reglas_aplicadas" pon los números (entre corchetes) de las
REGLAS DE LA EMPRESA que usaste. Responde SOLO un JSON:
{"nota": "…", "lineas": [{"n": 1, "producto": "código", "centro_costos": "nombre", "nota": "…"}], "reglas_aplicadas": [1],
 "dudas": ["…"]}"""

INSTRUCCIONES_REGLA = """Eres el agente contable de la empresa. Contabilidad corrigió una cuenta que tú propusiste y quiere que
aprendas a hacerlo así en adelante. Redacta UNA regla corta (1 a 3 frases), general pero precisa, que explique cuándo
aplica (el concepto, no una factura puntual: no pongas números de factura ni valores) y a qué cuenta o grupo de cuentas va.
Usa los nombres de las cuentas del catálogo. Si contabilidad explicó el motivo, úsalo.
Si una de las REGLAS PARECIDAS ya trata lo mismo, no crees otra: devuelve en "texto" esa regla actualizada (que incluya la
corrección sin perder lo que ya decía) y en "actualiza" su número; si no, "actualiza": null. Responde SOLO un JSON:
{"texto": "…", "cuentas": "códigos que menciona la regla, separados por coma", "actualiza": null}"""

INSTRUCCIONES_LEER = """Lees una factura electrónica colombiana (PDF o imagen) y devuelves sus datos EXACTOS como aparecen.
No inventes: si un dato no aparece, null. Valores como números (sin $ ni puntos de miles; decimales con punto).
"es_cuenta_de_cobro": true si el documento está titulado «Cuenta de cobro» (no factura electrónica); si no, false.
Fechas siempre en formato AAAA-MM-DD (convierte «23/12/2026» o «23-dic-2026» a «2026-12-23»).
"fecha_vencimiento": búscala como «Fecha de vencimiento», «Vence», «Fecha límite de pago», «Fecha de pago» o «Vencimiento».
Si no hay fecha pero sí un plazo («crédito 30 días», «plazo 30 días», «30 días»), pon null en la fecha y el número de días en
"plazo_dias"; si no, "plazo_dias": null.
"retenciones": las retenciones que la factura muestra (retención en la fuente / retefuente, rete IVA, rete ICA), en pesos; 0 si
no aparecen.
Responde SOLO un JSON:
{"es_cuenta_de_cobro": false, "cufe": "…", "tipo": "factura|nota_credito|nota_debito", "prefijo": "…", "numero": "…", "fecha_emision": "AAAA-MM-DD",
 "fecha_vencimiento": "AAAA-MM-DD", "plazo_dias": null, "forma_pago": "Contado|Credito", "emisor_nit": "sin DV", "emisor_dv": "…",
 "emisor_nombre": "…", "comprador_nit": "sin DV", "comprador_nombre": "…", "subtotal": 0, "iva": 0, "total": 0,
 "retenciones": {"rete_fuente": 0, "rete_iva": 0, "rete_ica": 0},
 "lineas": [{"codigo": "…", "descripcion": "…", "cantidad": 1, "valor_unitario": 0, "subtotal": 0, "iva_pct": 19, "iva_valor": 0}]}"""


def _json(texto: str) -> dict:
    i, j = texto.find("{"), texto.rfind("}")
    if i < 0 or j <= i:
        raise ia.IAError(502, "La IA no devolvió una respuesta legible")
    try:
        datos = json.loads(texto[i:j + 1])
    except ValueError as e:
        raise ia.IAError(502, "La IA no devolvió una respuesta legible") from e
    if not isinstance(datos, dict):
        raise ia.IAError(502, "La IA no devolvió una respuesta legible")
    return datos


SOLO_JSON = "Responde únicamente con el objeto JSON pedido, completo y sin texto antes ni después."


def completar_json(instrucciones: str, mensajes: list[dict], modelo: str, max_tokens: int) -> tuple[dict, ia.Respuesta]:
    """Pide un JSON a la IA. Los modelos que razonan antes de responder pueden gastarse los tokens pensando y dejar la
    respuesta cortada o vacía: si no se puede leer, se reintenta una vez con el doble de espacio pidiendo solo el JSON."""
    r = ia.completar(instrucciones, mensajes, modelo=modelo, max_tokens=max_tokens)
    try:
        return _json(r.texto), r
    except ia.IAError:
        log.warning("Respuesta ilegible de la IA (fin=%s, %s tokens de salida, %s caracteres); se reintenta",
                    r.fin or "?", r.tokens_salida, len(r.texto))
    r2 = ia.completar(instrucciones, [*mensajes, {"role": "user", "content": SOLO_JSON}], modelo=modelo, max_tokens=max_tokens * 2)
    r2.tokens_entrada += r.tokens_entrada
    r2.tokens_salida += r.tokens_salida
    try:
        return _json(r2.texto), r2
    except ia.IAError as e:
        motivo = "se quedó sin espacio para responder (pruebe otro modelo en Buzón y catálogos)" if r2.fin == "length" else "no devolvió una respuesta legible"
        raise ia.IAError(502, f"La IA {motivo}") from e


def _reglas_texto(reglas: list[tuple[int, str]]) -> str:
    if not reglas:
        return "(todavía no hay reglas de la empresa)"
    return "\n".join(f"[{i}] {t}" for i, t in reglas)


def proponer(factura: dict, productos: list[tuple[str, str]], centros: list[str], historial: list[dict], modelo: str = "",
             reglas: list[tuple[int, str]] | None = None, ejemplos: list[dict] | None = None,
             opciones: list[dict] | None = None) -> tuple[dict, ia.Respuesta]:
    """factura: {"proveedor", "nit", "lineas": [{"n", "descripcion", "cantidad", "valor", "iva_pct"}]}.
    reglas: [(número, texto)] de las reglas de la empresa que vienen al caso (RAG); productos: las cuentas candidatas.
    El orden del contexto va de lo más estable a lo más cambiante (aprovecha el caché de instrucciones del proveedor)."""
    contexto = ("REGLAS DE LA EMPRESA (mandan sobre la norma general):\n" + _reglas_texto(reglas or [])
                + "\n\nCATÁLOGO DE CUENTAS (código nombre):\n" + "\n".join(f"{c} {n}" for c, n in productos)
                + "\n\nCENTROS DE COSTOS: " + json.dumps(centros, ensure_ascii=False)
                + "\n\nOPCIONES DE ESTE PROVEEDOR EN WORLD OFFICE (producto, nombre, veces, última fecha):\n"
                + json.dumps([[o["producto"], o["nombre"], o["compras"], o["ultima_fecha"]] for o in opciones or []], ensure_ascii=False)
                + "\n\nHISTORIAL DE ESTE PROVEEDOR (cómo se registró antes):\n" + json.dumps(historial[:15], ensure_ascii=False)
                + "\n\nEJEMPLOS DE OTROS PROVEEDORES (conceptos parecidos ya contabilizados):\n" + json.dumps(ejemplos or [], ensure_ascii=False))
    return completar_json(INSTRUCCIONES_PROPONER + "\n\n" + contexto,
                          [{"role": "user", "content": "FACTURA:\n" + json.dumps(factura, ensure_ascii=False)}], modelo, 6000)


def redactar_regla(caso: dict, productos: list[tuple[str, str]], reglas: list[tuple[int, str]], modelo: str = "") -> tuple[dict, ia.Respuesta]:
    """caso: {"proveedor", "descripcion", "cuenta_agente", "cuenta_correcta", "motivo"} → {"texto", "cuentas", "actualiza"}.
    reglas: las reglas existentes más parecidas (para actualizar en vez de duplicar)."""
    nombres = dict(productos)
    caso = {**caso, "nombre_cuenta_agente": nombres.get(caso.get("cuenta_agente", ""), ""),
            "nombre_cuenta_correcta": nombres.get(caso.get("cuenta_correcta", ""), "")}
    d, r = completar_json(INSTRUCCIONES_REGLA + "\n\nREGLAS PARECIDAS QUE YA EXISTEN:\n" + _reglas_texto(reglas)
                          + "\n\nCATÁLOGO DE CUENTAS (código nombre):\n" + "\n".join(f"{c} {n}" for c, n in productos),
                          [{"role": "user", "content": "CORRECCIÓN:\n" + json.dumps(caso, ensure_ascii=False)}], modelo, 3000)
    try:
        actualiza = int(d.get("actualiza")) if d.get("actualiza") not in (None, "", "null") else None
    except (TypeError, ValueError):
        actualiza = None
    if actualiza not in {i for i, _ in reglas}:
        actualiza = None
    return {"texto": str(d.get("texto") or "").strip()[:2000], "cuentas": str(d.get("cuentas") or "").strip()[:200], "actualiza": actualiza}, r


def _n(v) -> float:
    try:
        return float(str(v).replace(",", "")) if v not in (None, "") else 0.0
    except ValueError:
        return 0.0


MESES = {m: i for i, m in enumerate(["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"], start=1)}


def _fecha(v) -> date | None:
    """AAAA-MM-DD; también lo que a veces devuelve la IA: 23/12/2026, 23-12-2026, 2026/12/23, 23-dic-2026, 23 de diciembre de 2026."""
    t = str(v or "").strip().lower()
    if not t or t in ("null", "none"):
        return None
    try:
        return date.fromisoformat(t[:10])
    except ValueError:
        pass
    try:
        if m := re.match(r"^(\d{4})[/.-](\d{1,2})[/.-](\d{1,2})", t):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", t):  # en Colombia: día/mes/año
            return date(int(m[3]), int(m[2]), int(m[1]))
        if m := re.match(r"^(\d{1,2})(?:\s+de\s+|[\s/.-]+)([a-záéíóú]{3})[a-záéíóú]*\.?(?:\s+de\s+|[\s/.-]+)(\d{2,4})", t):
            anio = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
            return date(anio, MESES[m[2][:3]], int(m[1])) if m[2][:3] in MESES else None
    except ValueError:
        return None
    return None


def leer_pdf(nombre: str, contenido: bytes, modelo: str = "") -> Factura:
    """Factura sin XML: la IA lee el PDF. Se marca para verificar."""
    parte = {"type": "file", "file": {"filename": nombre, "file_data": "data:application/pdf;base64," + base64.b64encode(contenido).decode()}}
    d, _ = completar_json(INSTRUCCIONES_LEER, [{"role": "user", "content": [{"type": "text", "text": f"Archivo: {nombre}"}, parte]}],
                          modelo, 8000)
    lineas = []
    for i, x in enumerate(d.get("lineas") or [], start=1):
        if not isinstance(x, dict):
            continue
        cantidad = _n(x.get("cantidad")) or 1.0
        subtotal = _n(x.get("subtotal")) or _n(x.get("valor_unitario")) * cantidad
        lineas.append(Linea(i, str(x.get("codigo") or "")[:60], str(x.get("descripcion") or "")[:500], cantidad,
                            round(subtotal / cantidad, 4), subtotal, _n(x.get("iva_pct")), _n(x.get("iva_valor"))))
    if not lineas or not d.get("emisor_nit"):
        raise FacturaInvalida(f"La IA no encontró una factura en «{nombre}»")
    numero = str(d.get("numero") or "")
    emision = _fecha(d.get("fecha_emision"))
    vence = _fecha(d.get("fecha_vencimiento"))
    plazo = int(_n(d.get("plazo_dias")))
    if vence is None and emision and 0 < plazo <= 365:
        vence = emision + timedelta(days=plazo)
    rete = d.get("retenciones") if isinstance(d.get("retenciones"), dict) else {}
    retenciones = {k: round(abs(_n(rete.get(k))), 2) for k in ("rete_fuente", "rete_iva", "rete_ica") if _n(rete.get(k))}
    return Factura(
        cufe=str(d.get("cufe") or "").strip() or f"{solo_nit(str(d.get('emisor_nit')))}-{d.get('prefijo') or ''}{numero}",
        tipo=d.get("tipo") if d.get("tipo") in ("factura", "nota_credito", "nota_debito") else "factura",
        prefijo=str(d.get("prefijo") or "")[:20], numero=numero[:40], fecha_emision=emision,
        fecha_vencimiento=vence,  # None si no aparece: al registrarla se pone la de emisión y se avisa
        forma_pago="Credito" if str(d.get("forma_pago") or "").lower().startswith("cr") else "Contado", moneda="COP",
        emisor_nit=solo_nit(str(d.get("emisor_nit"))), emisor_dv=str(d.get("emisor_dv") or "")[:2],
        emisor_nombre=str(d.get("emisor_nombre") or "")[:200], comprador_nit=solo_nit(str(d.get("comprador_nit") or "")),
        comprador_nombre=str(d.get("comprador_nombre") or "")[:200], subtotal=_n(d.get("subtotal")), iva=_n(d.get("iva")),
        total=_n(d.get("total")), retenciones=retenciones, lineas=lineas, cuenta_cobro=d.get("es_cuenta_de_cobro") is True,
    )
