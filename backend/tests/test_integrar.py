"""Contabilidad para Integrar: las facturas llegan del Excel de documentos recibidos de la DIAN (sin productos); el producto
sale de los productos por proveedor de World Office. Datos inventados."""

from datetime import date, datetime as dt

import pytest
import xlrd

from tests.conftest import xlsx
from tests.test_contabilidad import _compras_por_proveedor, zip_factura

API = "/api/contabilidad"
TIPO = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
INTEGRAR_NIT = "901539801"
ENC = ["Tipo de documento", "CUFE/CUDE", "Folio", "Prefijo", "Divisa", "Forma de Pago", "Medio de Pago", "Fecha Emisión",
       "Fecha Recepción", "NIT Emisor", "Nombre Emisor", "NIT Receptor", "Nombre Receptor", "IVA", "ICA", "IC", "INC", "Timbre",
       "INC Bolsas", "IN Carbono", "IN Combustibles", "IC Datos", "ICL", "INPP", "IBUA", "ICUI", "Rete IVA", "Rete Renta",
       "Rete ICA", "Total", "Estado", "Grupo"]


def fila(cufe, folio, prefijo, nit, nombre, iva, total, inc=0, tipo="Factura electrónica", grupo="Recibido", receptor=INTEGRAR_NIT):
    return [tipo, cufe, folio, prefijo, "COP", "1", "10", "20-11-2026", "2026-11-21T10:00:00", nit, nombre, receptor,
            "INTEGRAR SECURITY GROUP LTDA", iva, 0, 0, inc, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, total, "Aprobado", grupo]


@pytest.fixture
def integrar(admin):
    assert admin.post("/api/plataforma/empresa", json={"codigo": "integrar"}).status_code == 200
    return admin


def test_integrar_arranca_con_sus_datos_y_sin_correo(integrar):
    c = integrar.get(f"{API}/config").json()["data"]
    assert (c["empresa_nombre"], c["empresa_nit"], c["fuente"]) == ("INTEGRAR SECURITY GROUP LTDA", INTEGRAR_NIT, "dian")
    assert (c["tipo_documento"], c["prefijo"], c["ultimo_fc"]) == ("FC", "FC", 2611014)
    assert (c["tipo_documento_ds"], c["prefijo_ds"], c["ultimo_ds"]) == ("FC", "DS", 59)
    leg = integrar.get(f"{API}/legalizaciones/config/datos").json()["data"]
    assert (leg["tipo_documento"], leg["prefijo"], leg["ultimo_numero"]) == ("NC", "LG", 0)
    assert integrar.get(f"{API}/resumen").json()["data"]["fuente"] == "dian"
    assert integrar.post(f"{API}/buzon/leer").status_code == 409  # en Integrar no se revisa el correo


def test_excel_de_la_dian_con_productos_por_proveedor(integrar):
    compras = _compras_por_proveedor([
        ["519530 UTILES PAPELERIA", "PAPELERIA PRUEBA SAS  900000001", "Und.", 10000, dt(2026, 3, 1)],
        ["519530 UTILES PAPELERIA", "PAPELERIA PRUEBA SAS  900000001", "Und.", 12000, dt(2026, 5, 1)],
        ["513525 ACUEDUCTO", "SERVICIOS PRUEBA SA  900000002", "Und.", 50000, dt(2026, 1, 1)],
        ["513525 ACUEDUCTO", "SERVICIOS PRUEBA SA  900000002", "Und.", 50000, dt(2026, 2, 1)],
        ["519595 OTROS", "SERVICIOS PRUEBA SA  900000002", "Und.", 9000, dt(2026, 2, 3)],
    ])
    assert integrar.post(f"{API}/productos-proveedor/importar", files={"archivo": ("c.xlsx", compras, TIPO)}).status_code == 200

    excel = xlsx([ENC,
                  fila("cufe-a", "4548", "FE45", "900000001", "PAPELERIA PRUEBA SAS", 1900, 11900),
                  fila("cufe-b", "77", "SP", "900000002", "SERVICIOS PRUEBA SA", 0, 58000, inc=0),
                  fila("cufe-c", "9", "RS", "900000003", "RESTAURANTE PRUEBA", 0, 10800, inc=800),
                  fila("cufe-d", "1", "IN", "900000004", "OTRA EMPRESA", 0, 5000, grupo="Emitido"),
                  fila("cufe-e", "2", "NC", "900000001", "PAPELERIA PRUEBA SAS", 0, 1000, tipo="Nota crédito electrónica")])
    r = integrar.post(f"{API}/dian/importar", files={"archivo": ("dian.xlsx", excel, TIPO)})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["nuevas"] == 4 and d["ignoradas"] == 1  # la emitida no es una compra
    # Volver a subir el mismo Excel no duplica
    assert integrar.post(f"{API}/dian/importar", files={"archivo": ("dian.xlsx", excel, TIPO)}).json()["data"]["nuevas"] == 0

    lista = {f["numero"]: f for f in integrar.get(f"{API}/facturas?estado=pendiente").json()["data"]}
    a = integrar.get(f"{API}/facturas/{lista['4548']['id']}").json()["data"]
    assert a["leida_con"] == "dian" and a["prefijo"] == "FE45" and a["fecha_emision"] == "2026-11-20"
    assert [(x["cantidad"], x["valor_unitario"], x["iva_pct"], x["producto"]) for x in a["lineas"]] == [(1, 10000, 19, "519530")]
    # Proveedor con dos productos: queda el más usado y se avisa
    b = integrar.get(f"{API}/facturas/{lista['77']['id']}").json()["data"]
    assert b["lineas"][0]["producto"] == "513525" and b["lineas"][0]["iva_pct"] == 0
    assert any("2 productos" in x for x in b["avisos"])
    # El impoconsumo queda dentro del valor de la línea
    c = integrar.get(f"{API}/facturas/{lista['9']['id']}").json()["data"]
    assert c["lineas"][0]["valor_unitario"] == 10800 and any("INC" in x for x in c["avisos"])
    assert integrar.get(f"{API}/facturas?estado=aparte").json()["data"][0]["tipo"] == "nota_credito"

    # Al subir el zip de una factura que vino del Excel, se reemplaza con el detalle de los productos
    zipf = zip_factura(numero="555", cufe="cufe-b", comprador_nit=INTEGRAR_NIT)
    r = integrar.post(f"{API}/cargar", files=[("archivos", ("f.zip", zipf, "application/zip"))])
    assert r.status_code == 200 and len(r.json()["data"]["nuevas"]) == 1, r.text
    nueva = r.json()["data"]["nuevas"][0]
    assert nueva["leida_con"] == "xml" and nueva["origen"] == "dian"
    assert integrar.get(f"{API}/facturas/{lista['77']['id']}").status_code == 404

    # Plano con los datos de Integrar
    f = integrar.put(f"{API}/facturas/{a['id']}", json={"nota": "PAPELERIA", "lista": True, "lineas": [
        {"id": a["lineas"][0]["id"], "producto": "519530", "centro_costos": "Administracion", "nota": "papeleria"}]})
    assert f.status_code == 200, f.text
    p = integrar.post(f"{API}/plano", json={"fecha": date(2026, 11, 30).isoformat(), "ids": [a["id"]]})
    assert p.status_code == 200, p.text
    hoja = xlrd.open_workbook(file_contents=p.content).sheet_by_index(0)
    fila1 = dict(zip(hoja.row_values(0), hoja.row_values(1)))
    assert fila1["Encab: Empresa"] == "INTEGRAR SECURITY GROUP LTDA" and fila1["Encab: No. Dto Ext"] in (4548, "4548")
    assert (fila1["Encab: Tipo Documento"], fila1["Encab: Prefijo"], fila1["Encab: Documento Número"]) == ("FC", "FC", 2611015)


def test_excel_que_no_es_de_la_dian(integrar):
    r = integrar.post(f"{API}/dian/importar", files={"archivo": ("x.xlsx", xlsx([["Nombre", "Valor"], ["a", 1]]), TIPO)})
    assert r.status_code == 422 and "CUFE" in r.text
