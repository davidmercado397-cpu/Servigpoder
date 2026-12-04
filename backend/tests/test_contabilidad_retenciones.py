"""Contabilidad: fecha de vencimiento de las facturas escaneadas (las lee la IA), retenciones informativas (no van en el plano)
y centros de costos de World Office. Datos inventados."""

import json
from datetime import date

import httpx
import xlrd

from app.apps.contabilidad.services.ia_contable import _fecha
from app.core import ia
from app.core.config import get_settings
from tests.test_contabilidad import SPEED_NIT, speed, zip_factura  # noqa: F401  (speed es un fixture)

API = "/api/contabilidad"


def test_fechas_que_devuelve_la_ia():
    assert _fecha("2026-12-23") == date(2026, 12, 23)
    assert _fecha("23/12/2026") == date(2026, 12, 23)
    assert _fecha("23-12-2026") == date(2026, 12, 23)
    assert _fecha("2026/12/23") == date(2026, 12, 23)
    assert _fecha("23-dic.-26") == date(2026, 12, 23)
    assert _fecha("23 de diciembre de 2026") == date(2026, 12, 23)
    assert _fecha(None) is None and _fecha("null") is None and _fecha("31/02/2026") is None


def _ia_lee(monkeypatch, leida: dict):
    """La IA lee el PDF con `leida` y propone producto y centro de costos."""
    monkeypatch.setattr(get_settings(), "ia_api_key", "sk-or-prueba")

    def falso(request: httpx.Request) -> httpx.Response:
        cuerpo = json.loads(request.content)
        if "Lees una factura electrónica" in cuerpo["messages"][0]["content"]:
            respuesta = leida
        else:
            respuesta = {"nota": "SERVICIO", "lineas": [{"n": 1, "producto": "", "centro_costos": "Ventas", "nota": "servicio"}]}
        return httpx.Response(200, json={"model": "m", "usage": {}, "choices": [{"message": {"content": json.dumps(respuesta)}}]})

    monkeypatch.setattr(ia, "cliente_http", lambda: httpx.Client(transport=httpx.MockTransport(falso)))


def _leida(numero, **extra):
    return {"cufe": f"esc-{numero}", "tipo": "factura", "prefijo": "FE", "numero": numero, "fecha_emision": "2026-11-23",
            "forma_pago": "Credito", "emisor_nit": "900000009", "emisor_nombre": "PROVEEDOR PRUEBA SAS", "comprador_nit": SPEED_NIT,
            "comprador_nombre": "SPEED", "subtotal": 100000, "iva": 19000, "total": 119000,
            "lineas": [{"descripcion": "Servicio de mantenimiento", "cantidad": 1, "valor_unitario": 100000, "subtotal": 100000,
                        "iva_pct": 19, "iva_valor": 19000}], **extra}


def _subir_pdf(cliente, nombre="escaneada.pdf"):
    r = cliente.post(f"{API}/cargar", files=[("archivos", (nombre, b"%PDF-1.4 escaneada", "application/pdf"))])
    assert r.status_code == 200 and r.json()["data"]["nuevas"], r.text
    return cliente.get(f"{API}/facturas/{r.json()['data']['nuevas'][0]['id']}").json()["data"]


def test_vencimiento_de_la_factura_escaneada(speed, monkeypatch):
    # La IA devuelve la fecha como sale en la factura (día/mes/año): antes se perdía y quedaba la de emisión
    _ia_lee(monkeypatch, _leida("1", fecha_vencimiento="23/12/2026"))
    d = _subir_pdf(speed)
    assert d["fecha_vencimiento"] == "2026-12-23"
    assert not any("vencimiento" in a for a in d["avisos"])
    # Solo con el plazo («crédito 30 días»): emisión + 30 días
    _ia_lee(monkeypatch, _leida("2", fecha_vencimiento=None, plazo_dias=30))
    assert _subir_pdf(speed, "b.pdf")["fecha_vencimiento"] == "2026-12-23"
    # Sin fecha ni plazo: la de emisión, con aviso, y contabilidad la corrige
    _ia_lee(monkeypatch, _leida("3", fecha_vencimiento=None))
    d = _subir_pdf(speed, "c.pdf")
    assert d["fecha_vencimiento"] == "2026-11-23" and any("no trae la fecha de vencimiento" in a for a in d["avisos"])
    r = speed.put(f"{API}/facturas/{d['id']}", json={"nota": "SERVICIO", "fecha_vencimiento": "2027-01-15"})
    assert r.status_code == 200 and r.json()["data"]["fecha_vencimiento"] == "2027-01-15"
    assert speed.put(f"{API}/facturas/{d['id']}", json={"nota": "SERVICIO", "fecha_vencimiento": "2026-11-01"}).status_code == 422


def test_retenciones_informativas(speed, monkeypatch):
    _ia_lee(monkeypatch, _leida("4", fecha_vencimiento="2026-12-23", retenciones={"rete_fuente": 4000, "rete_iva": 0}))
    d = _subir_pdf(speed)
    assert d["retenciones"] == [{"tipo": "rete_fuente", "valor": 4000.0, "va": True, "origen": "factura", "concepto": ""}]
    assert (d["total_retenciones"], d["neto_pagar"]) == (4000, 115000)
    # La de la factura no va; se pone a mano una de ICA
    r = speed.put(f"{API}/facturas/{d['id']}", json={"nota": "SERVICIO", "retenciones": [
        {**d["retenciones"][0], "va": False}, {"tipo": "rete_ica", "valor": 966, "concepto": "ICA 9,66 x mil"}]})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert [(x["tipo"], x["va"], x["origen"]) for x in d["retenciones"]] == [("rete_fuente", False, "factura"), ("rete_ica", True, "manual")]
    assert (d["total_retenciones"], d["neto_pagar"]) == (966, 118034)
    # Guardar sin enviar retenciones no las borra
    assert len(speed.put(f"{API}/facturas/{d['id']}", json={"nota": "SERVICIO"}).json()["data"]["retenciones"]) == 2
    assert speed.put(f"{API}/facturas/{d['id']}", json={"nota": "X", "retenciones": [{"tipo": "inventada", "valor": 1}]}).status_code == 422

    # Las retenciones no van en el plano; el centro de costos lleva su código de World Office
    r = speed.put(f"{API}/facturas/{d['id']}", json={"nota": "SERVICIO", "lista": True, "lineas": [
        {"id": d["lineas"][0]["id"], "producto": "513505", "centro_costos": "Ventas", "nota": "servicio"}]})
    assert r.status_code == 200, r.text
    p = speed.post(f"{API}/plano", json={"fecha": "2026-12-04", "ids": [d["id"]]})
    hoja = xlrd.open_workbook(file_contents=p.content).sheet_by_index(0)
    assert hoja.nrows == 2 and not any("ete" in str(c) for c in hoja.row_values(0))
    fila = dict(zip(hoja.row_values(0), hoja.row_values(1)))
    assert (fila["Detalle: Centro costos"], fila["Detalle : Código Centro Costos"]) == ("Ventas", "2")
    assert xlrd.xldate_as_datetime(fila["Detalle: Vencimiento"], 0).date() == date(2026, 12, 23)


def test_centros_de_costos_de_world_office(speed):
    centros = {c["nombre"]: c["codigo"] for c in speed.get(f"{API}/centros").json()["data"]}
    assert centros == {"Administracion": "4", "Produccion": "3", "Ventas": "2"}


def test_factura_del_xml_sin_centro_queda_en_administracion(speed):
    r = speed.post(f"{API}/cargar", files=[("archivos", ("f.zip", zip_factura(cufe="sin-centro"), "application/zip"))])
    d = speed.get(f"{API}/facturas/{r.json()['data']['nuevas'][0]['id']}").json()["data"]
    assert {x["centro_costos"] for x in d["lineas"]} == {"Administracion"}
