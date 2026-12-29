"""Validación Simetric: PODER de las armas contra la base comercial, regla de familia, exámenes, agendamientos y correo semanal."""

from datetime import date, datetime, timedelta, timezone
from io import BytesIO

import pytest
import xlwt
from openpyxl import load_workbook

from app.apps.armados.models import ArmCita, ArmConfig
from app.apps.armados.services import correo_semanal, cruce
from app.apps.armados.services.armas import codigo_poder
from app.apps.capacidad.models import ProgramacionCarga, ProgramacionDia, ProgramacionFila, Puesto, Ubicacion
from app.core import correo
from tests.conftest import ACCESOS, archivo, entrar, xlsx

API = "/api/armados"
HOY = cruce.hoy_colombia()



def _dias(n: int) -> date:
    return HOY + timedelta(days=n)


@pytest.fixture
def base(db, en_empresa):
    """Base comercial y programación de Servigpoder, como las deja Capacidad operativa."""
    with en_empresa("servigpoder") as s:
        ubis = {c: Ubicacion(codigo=c, nombre=n, ciudad=ciu) for c, n, ciu in (
            ("57", "C.R. BALCONES", "CALI"), ("257", "COMFAMILIAR", "PASTO"), ("3", "CONDOMINIO INDUSTRIAL LA NUBIA I", "CALI"),
            ("16", "PARQUE INDUSTRIAL LA NUBIA II", "CALI"), ("90", "EDIFICIO SIN ARMA", "CALI"), ("47", "CVC EDIFICIO ADMINISTRATIVO", "CALI"))}
        s.add_all(ubis.values())
        s.flush()
        puestos = {c: Puesto(codigo=c, ubicacion_id=ubis[u].id, descripcion=f"PUESTO {c}") for c, u in (
            ("57", "57"), ("57-4", "57"), ("57A", "57"), ("57-Z", "57"), ("257-10", "257"), ("257-12A", "257"), ("3-1", "3"), ("16", "16"), ("90", "90"),
            ("47-1A", "47"))}
        s.add_all(puestos.values())
        s.flush()
        carga = ProgramacionCarga(archivo="prog.xlsx", desde=_dias(-3), hasta=_dias(10), anio=HOY.year, mes=HOY.month, resumen={})
        s.add(carga)
        s.flush()

        def programar(ced, nombre, puesto, clase="trabajo", siesa=None, ubi="", dia=1):
            f = ProgramacionFila(carga_id=carga.id, cedula=ced, nombre=nombre, puesto_id=puestos[puesto].id if puesto else None, puesto_siesa=siesa or puesto,
                                 ubicacion_siesa=ubi, ubicacion_nombre="APOSTAR PEREIRA" if puesto == "90" else "")
            f.dias.append(ProgramacionDia(fecha=_dias(dia), codigo="X", clase=clase))
            s.add(f)

        programar("101", "ANA TITULAR", "57-4")
        programar("102", "BETO FAMILIA", "57A")  # el arma está en 57-4, pero es la misma ubicación
        programar("103", "CARLA RELEVO", "57-Z")
        programar("104", "DARIO DESCANSA", "57", clase="descanso")  # sin turno: no cuenta
        programar("105", "ELSA SIN ARMA", "90", ubi="90")
        programar("106", "FABIO COMFAMILIAR", "257-10")
        programar("107", "GINA SIN EQUIVALENCIA", None, siesa="57-99", ubi="57")  # SIESA trae un puesto que no está en la base
        s.commit()
    return puestos


def _armas(*filas) -> bytes:
    cab = ["CODIGO", "ACCESO", "SERIE", "CLASE DE ARMA", "FECHA DE VENCIMIENTO", "CIUDAD O MUNICIPIO", "PODER", "CLIENTE", "UBICACIÓN"]
    return xlsx([["CONTROL DE ARMAMENTO"], [], cab, *[[c, "VER", s, "REVOLVER", "2029-09-08", ciu, p, cli, u] for c, s, ciu, p, cli, u in filas]])


ARMAS = [("ARM-001", "S1", "CALI", "57 4", "CONJUNTO RESIDENCIAL BALCONES", "PORTERIA"), ("ARM-002", "S2", "CALI", 0, "SERVIGPODER CALI", "ARMERILLO"),
         ("ARM-003", "S3", "CALI", None, "CONDOMINIO INDUSTRIAL LA NUBIA 1", "RONDA"), ("ARM-004", "S4", "SOGAMOSO", None, "COSERVICIOS", "PTAR"),
         ("ARM-005", None, None, None, "Pendiente", None)]


def _simetric(*filas) -> bytes:
    """El .xls de Simetric: la cédula es un número y las fechas son fechas de Excel."""
    libro = xlwt.Workbook()
    hoja = libro.add_sheet("ARMAS")
    f = xlwt.easyxf(num_format_str="yyyy-mm-dd hh:mm")
    for j, t in enumerate(["Sede", "No Orden", "Número Id", "Nombre Completo", "Fecha Hora", "Estado", "Resultado", "Fecha Solicitud", "Fecha Exp Cert", "No Certificado"]):
        hoja.write(0, j, t)
    for i, (ced, nombre, cita, estado, res, exp) in enumerate(filas, start=1):
        for j, v in ((0, "CRC CALI"), (1, "71-1"), (2, ced), (3, nombre), (5, estado), (6, res)):
            hoja.write(i, j, v)
        hoja.write(i, 4, datetime.combine(cita, datetime.min.time()).replace(hour=8), f)
        if exp:
            hoja.write(i, 8, exp, f)
            hoja.write(i, 9, 1000 + i)
    buf = BytesIO()
    libro.save(buf)
    return buf.getvalue()


EXAMENES = [(101, "ANA TITULAR", _dias(-100), "CUMPLIDA", "APTO", _dias(-100)), (102, "BETO FAMILIA", _dias(-350), "CUMPLIDA", "APTO", _dias(-350)),
            (103, "CARLA RELEVO", _dias(-400), "CUMPLIDA", "APTO", _dias(-400)), (106, "FABIO COMFAMILIAR", _dias(-40), "CUMPLIDA", "NO APTO", _dias(-40)),
            (107, "GINA", _dias(-2), "PENDIENTE", "", None)]


def _subir(c, tipo, contenido, nombre="a.xlsx"):
    return c.post(f"{API}/cargas/{tipo}", files=archivo(contenido, nombre) if nombre.endswith("x") else {"archivo": (nombre, contenido, "application/vnd.ms-excel")})


def _estados(c, **f) -> dict:
    return {p["cedula"]: p["estado"] for p in c.get(f"{API}/personal", params=f).json()["data"]}


@pytest.fixture
def cargado(admin, base):
    assert _subir(admin, "armas", _armas(*ARMAS)).status_code == 201
    r = _subir(admin, "examenes", _simetric(*EXAMENES), "simetric.xls")
    assert r.status_code == 201, r.text
    assert r.json()["data"] | {"sin_fecha": 0} == {"nuevos": 4, "actualizados": 0, "aptos": 3, "no_aptos": 1, "pendientes": 1, "suspendidos": 0, "citas_cerradas": 0,
                                                    "sin_fecha": 0}
    return admin


def test_poder_escrito_de_varias_formas():
    assert [codigo_poder(x) for x in ("257 10", "257.10", "257-10", "14  1", "47 A", "47-J", "257 12 A", "47-1 A", "057")] == [
        "257-10", "257-10", "257-10", "14-1", "47-A", "47-J", "257-12-A", "47-1-A", "57"]


def test_armas_contra_la_base_comercial(admin, base):
    r = _subir(admin, "armas", _armas(*ARMAS))
    assert r.status_code == 201, r.text
    assert r.json()["data"] == {"armas": 4, "nuevas": 4, "movidas": 0, "retiradas": 0, "asignadas": 1, "armerillo": 1, "por_resolver": 2}
    armas = {a["codigo"]: a for a in admin.get(f"{API}/armas").json()["data"]}
    assert (armas["ARM-001"]["puesto"], armas["ARM-001"]["ubicacion"]["codigo"], armas["ARM-002"]["estado"]) == ("57-4", "57", "armerillo")
    assert armas["ARM-003"]["sugerida"]["codigo"] == "3"  # LA NUBIA 1, no la 2
    assert armas["ARM-004"]["sugerida"] is None and "no se encontró" in armas["ARM-004"]["aviso"]

    # Se confirma la sugerida y la otra a mano; la siguiente carga lo recuerda
    ids = [a["id"] for a in armas.values()]
    assert admin.post(f"{API}/armas/confirmar", json={"ids": ids}).json()["data"]["confirmadas"] == 1
    u = admin.get(f"{API}/ubicaciones?q=sin arma").json()["data"][0]
    assert admin.put(f"{API}/armas/{armas['ARM-004']['id']}", json={"ubicacion_id": u["id"]}).json()["data"]["estado"] == "asignada"
    r = _subir(admin, "armas", _armas(*ARMAS)).json()["data"]
    assert (r["nuevas"], r["asignadas"], r["por_resolver"]) == (0, 3, 0)

    # El arma se movió (otro cliente): se ubica de nuevo. La que ya no viene queda por fuera
    movida = [ARMAS[0], ("ARM-004", "S4", "PASTO", "257 12 A", "COMFAMILIAR", "PARQUE")]
    r = _subir(admin, "armas", _armas(*movida)).json()["data"]
    assert (r["armas"], r["movidas"], r["retiradas"], r["asignadas"]) == (2, 1, 2, 2)
    assert {a["codigo"]: a["puesto"] for a in admin.get(f"{API}/armas").json()["data"]} == {"ARM-001": "57-4", "ARM-004": "257-12A"}


def test_primero_el_poder_y_luego_el_nombre(admin, base):
    filas = [("ARM-1", "A", "CALI", "57", "COMFAMILIAR", "PARQUE"),  # el código es de otro cliente
             ("ARM-2", "B", "CALI", "999 1", "COMFAMILIAR", "PARQUE"), ("ARM-3", "C", "PASTO", "257 99", "COMFAMILIAR", "NUEVO"),
             ("ARM-4", "D", "PASTO", "PENDIENTE", "COMFAMILIAR", "RONDERO")]
    _subir(admin, "armas", _armas(*filas))
    a = {x["codigo"]: x for x in admin.get(f"{API}/armas").json()["data"]}
    # Manda el PODER aunque el nombre no coincida; queda avisado para revisarlo
    assert (a["ARM-1"]["estado"], a["ARM-1"]["puesto"]) == ("asignada", "57") and "no se parece" in a["ARM-1"]["aviso"]
    assert a["ARM-2"]["estado"] == "por_resolver" and "no existe" in a["ARM-2"]["aviso"]
    # El puesto no existe pero la ubicación sí: con la regla de familia alcanza
    assert a["ARM-3"]["estado"] == "asignada" and a["ARM-3"]["ubicacion"]["codigo"] == "257" and "se usó la ubicación 257" in a["ARM-3"]["aviso"]
    assert a["ARM-4"]["estado"] == "por_resolver" and a["ARM-4"]["sugerida"]["codigo"] == "257"
    # La base comercial la llama «EDIFICIO SIN ARMA», pero SIESA la llama «APOSTAR PEREIRA»
    _subir(admin, "armas", _armas(("ARM-9", "Z", "PEREIRA", None, "APOSTAR S.A", "ALFIL 01")))
    assert admin.get(f"{API}/armas").json()["data"][0]["sugerida"]["codigo"] == "90"


def test_familia_estados_y_tablero(cargado):
    # Un arma en 57-4 cubre a toda la ubicación 57, relevos incluidos; 90 y 257 no tienen arma
    assert _estados(cargado) == {"103": "sin_vigente", "107": "sin_vigente", "102": "por_vencer", "101": "vigente"}
    t = cargado.get(f"{API}/tablero").json()["data"]
    assert t["personas"] == 4 and t["estados"] == {"no_apto": 0, "sin_vigente": 2, "por_vencer": 1, "vigente": 1}
    assert (t["agendados"], t["citas_sin_resultado"], t["sin_contrato"]) == (1, 1, 0)  # la orden pendiente de Simetric ya pasó
    assert t["clientes"][0]["ubicacion"] == "57" and t["armas"]["por_resolver"] == 2 and not t["programacion"]["vieja"]
    assert _estados(cargado, estado="sin_vigente,por_vencer") == {"103": "sin_vigente", "107": "sin_vigente", "102": "por_vencer"}
    # Vencido y nunca hecho son el mismo estado; primero sale a quien se le venció
    assert [p["cedula"] for p in cargado.get(f"{API}/personal?estado=sin_vigente").json()["data"]] == ["103", "107"]
    ficha = cargado.get(f"{API}/personal/101").json()["data"]
    assert ficha["ficha"]["puestos"][0]["puesto"] == "57-4" and ficha["examenes"][0]["vence"] == cruce.un_anio_despues(_dias(-100)).isoformat()
    libro = load_workbook(BytesIO(cargado.get(f"{API}/personal/excel").content))
    assert libro.active.max_row == 5 and libro.active["A2"].value == "Sin examen vigente"


def test_lleva_arma_en_capacidad_operativa(cargado, base):
    cap = "/api/capacidad/maestros/puestos"
    puestos = {p["codigo"]: p for p in cargado.get(cap).json()["data"]}
    assert puestos["57A"]["exige_examen"] and puestos["57A"]["lleva_arma"] is None and not puestos["90"]["exige_examen"]
    # «Sí» a un puesto sin arma en el archivo: activa su ubicación. «No»: ese puesto queda por fuera aunque la ubicación tenga arma
    assert cargado.patch(f"{cap}/{puestos['90']['id']}", json={"lleva_arma": "si"}).json()["data"]["lleva_arma"] is True
    assert cargado.post(f"{cap}/arma", json={"ids": [puestos["57A"]["id"]], "lleva_arma": "no"}).status_code == 200
    e = _estados(cargado)
    assert e["105"] == "sin_vigente" and "102" not in e and "101" in e
    cargado.patch(f"{cap}/{puestos['90']['id']}", json={"lleva_arma": "auto"})
    assert "105" not in _estados(cargado)
    # Si en Capacidad operativa cambian el código del puesto, el arma lo sigue
    cargado.patch(f"{cap}/{puestos['57-4']['id']}", json={"codigo": "57-44"})
    assert next(a for a in cargado.get(f"{API}/armas").json()["data"] if a["codigo"] == "ARM-001")["puesto"] == "57-44"


def test_contratos_activos(cargado):
    cab = ["Código interno", "Empleado", "Nombre del empleado", "Descripcion estado", "Descripcion del cargo", "Descripcion C.O.", "Fecha ingreso", "Cuenta bancaria"]
    filas = [[1, "101", "ANA MARIA TITULAR", "Activo", "VIGILANTE", "CALI", "2024-01-01", "999"], [2, "000103 ", "CARLA", "Activo", "VIGILANTE", "CALI", None, "1"],
             [3, "102", "BETO", "Retirado", "VIGILANTE", "CALI", None, "1"]]
    r = _subir(cargado, "contratos", xlsx([cab, *filas]))
    assert r.status_code == 201 and r.json()["data"]["contratos"] == 2, r.text
    p = {x["cedula"]: x for x in cargado.get(f"{API}/personal").json()["data"]}
    assert p["101"]["nombre"] == "ANA MARIA TITULAR" and p["103"]["contrato"] is True and p["102"]["contrato"] is False
    assert set(_estados(cargado, contrato="no")) == {"102", "107"}
    r = _subir(cargado, "contratos", _armas(*ARMAS))
    assert r.status_code == 422 and "contratos activos" in r.json()["error"]["message"]


def test_agendar_y_confirmar_resultados(cargado, db, en_empresa):
    r = cargado.post(f"{API}/citas", json={"cedulas": ["102", "103", "107", "555"], "fecha": _dias(5).isoformat(), "hora": "08:30", "sede": "CRC CALI"})
    assert r.status_code == 201 and r.json()["data"]["creadas"] == 2, r.text
    assert {o["cedula"] for o in r.json()["data"]["omitidas"]} == {"107", "555"}  # ya tenía la orden de Simetric; no existe
    assert cargado.post(f"{API}/citas", json={"cedulas": ["101"], "fecha": _dias(-1).isoformat()}).status_code == 422
    # Agendado no lo vuelve vigente: sigue sin examen vigente, con su cita
    p = {x["cedula"]: x for x in cargado.get(f"{API}/personal?cita=si").json()["data"]}
    assert set(p) == {"102", "103", "107"} and p["103"]["estado"] == "sin_vigente" and p["103"]["cita"]["sede"] == "CRC CALI"
    citas = {c["cedula"]: c for c in cargado.get(f"{API}/citas").json()["data"]}
    res = f"{API}/citas/resultado"
    assert cargado.post(res, json={"citas": [citas["103"]["id"]], "resultado": "apto"}).status_code == 422  # la cita es futura
    hoy = HOY.isoformat()
    assert cargado.post(res, json={"citas": [citas["102"]["id"], citas["103"]["id"]], "resultado": "apto", "fecha": hoy}).json()["data"]["registrados"] == 2
    assert cargado.post(res, json={"citas": [citas["107"]["id"]], "resultado": "no_apto"}).status_code == 200
    assert _estados(cargado) == {"107": "no_apto", "102": "vigente", "103": "vigente", "101": "vigente"}
    # Un resultado equivocado se deshace
    assert cargado.post(f"{API}/citas/{citas['103']['id']}/deshacer").status_code == 200
    assert _estados(cargado)["103"] == "sin_vigente"
    # No asistió: vuelve a la lista por agendar
    cargado.post(res, json={"citas": [citas["103"]["id"]], "resultado": "no_asistio", "fecha": hoy})
    assert _estados(cargado, cita="no", estado="sin_vigente") == {"103": "sin_vigente"}
    assert len(cargado.get(f"{API}/citas?vista=historia").json()["data"]) == 3


def test_el_archivo_nuevo_de_simetric_cierra_la_cita(cargado):
    cargado.post(f"{API}/citas", json={"cedulas": ["103"], "fecha": HOY.isoformat()})
    c = cargado.get(f"{API}/citas?q=CARLA").json()["data"][0]
    # Alguien marcó el resultado a mano y después llega el certificado: es el mismo examen, no dos
    cargado.post(f"{API}/citas", json={"cedulas": ["101"], "fecha": HOY.isoformat()})
    a = cargado.get(f"{API}/citas?q=ANA").json()["data"][0]
    cargado.post(f"{API}/citas/resultado", json={"citas": [a["id"]], "resultado": "apto"})
    nuevos = [(103, "CARLA RELEVO", HOY, "CUMPLIDA", "APTO", HOY), (101, "ANA TITULAR", HOY, "CUMPLIDA", "APTO", HOY)]
    r = _subir(cargado, "examenes", _simetric(*EXAMENES, *nuevos), "s.xls").json()["data"]
    assert (r["nuevos"], r["citas_cerradas"]) == (1, 1)
    assert len(cargado.get(f"{API}/personal/101").json()["data"]["examenes"]) == 2
    assert _estados(cargado)["103"] == "vigente"
    assert next(x for x in cargado.get(f"{API}/personal/103").json()["data"]["citas"] if x["id"] == c["id"])["estado"] == "apto"
    # Repetir la carga no duplica nada
    assert _subir(cargado, "examenes", _simetric(*EXAMENES, *nuevos), "s.xls").json()["data"]["nuevos"] == 0


def test_correo_semanal(cargado, en_empresa, monkeypatch):
    enviados = []
    monkeypatch.setattr(correo, "enviar", lambda ms: [enviados.append(m) or None for m in ms])
    conf = {"dias_aviso": 30, "dias_programacion": 15, "correos": "a@empresa.co; b@empresa.co", "correo_activo": True, "correo_dia": 0, "correo_hora": 7}
    assert cargado.put(f"{API}/config", json={**conf, "correos": "malo"}).status_code == 422
    assert cargado.put(f"{API}/config", json=conf).json()["data"]["correos"] == "a@empresa.co, b@empresa.co"
    assert cargado.post(f"{API}/correo/enviar").status_code == 200
    m = enviados.pop()
    assert m.para == ["a@empresa.co", "b@empresa.co"] and "CARLA RELEVO" in m.html and "BETO FAMILIA" in m.html and "no hay ninguno registrado" in m.html
    (nombre, (contenido, _)), = m.adjuntos.items()
    assert nombre.endswith(".xlsx") and load_workbook(BytesIO(contenido)).active.max_row == 5

    lunes = datetime(2027, 1, 4, 12, 0, tzinfo=timezone.utc)  # lunes 7:00 a. m. en Colombia
    with en_empresa("servigpoder") as s:
        s.get(ArmConfig, 1).programado_en = lunes - timedelta(days=2)
        s.commit()
        t = lambda ahora: correo_semanal.tarea_semanal(s, "servigpoder", ahora)  # noqa: E731
        assert not t(lunes - timedelta(minutes=5))
        assert t(lunes + timedelta(minutes=3)) and not t(lunes + timedelta(minutes=8))  # una sola vez
        assert not t(lunes + timedelta(days=2)) and t(lunes + timedelta(days=7, hours=1))
        s.get(ArmConfig, 1).correo_activo = False
        s.commit()
        assert not t(lunes + timedelta(days=14, hours=1))
    assert len(enviados) == 2
    assert [e["automatico"] for e in cargado.get(f"{API}/correo/envios").json()["data"]] == [True, True, False]


def test_programacion_repetida_toma_la_ultima_carga(cargado, en_empresa, base):
    # Una carga posterior de los mismos días reemplaza a la anterior: quien ya no está no se alerta
    with en_empresa("servigpoder") as s:
        c = ProgramacionCarga(archivo="nueva.xlsx", desde=_dias(0), hasta=_dias(10), anio=HOY.year, mes=HOY.month, resumen={})
        s.add(c)
        s.flush()
        f = ProgramacionFila(carga_id=c.id, cedula="101", nombre="ANA TITULAR", puesto_id=base["57"].id, puesto_siesa="57")
        f.dias.append(ProgramacionDia(fecha=_dias(2), codigo="X", clase="trabajo"))
        s.add(f)
        s.commit()
    assert _estados(cargado) == {"101": "vigente"}


def test_permisos(cargado, en_empresa):
    roles = {r["nombre"]: r["id"] for r in cargado.get("/api/roles").json()["data"]}
    acc = {**ACCESOS, "servigpoder": [*ACCESOS["servigpoder"], "armados"]}
    cargado.post("/api/usuarios", json={"accesos": acc, "username": "consulta", "nombre": "consulta", "password": "clave-segura-1", "roles": [roles["Consulta Validación Simetric"]]})
    cargado.post("/api/auth/logout")
    entrar(cargado, "consulta", "clave-segura-1")
    assert cargado.get(f"{API}/tablero").status_code == 200
    assert _subir(cargado, "armas", _armas(*ARMAS)).status_code == 403
    assert cargado.post(f"{API}/citas", json={"cedulas": ["101"], "fecha": HOY.isoformat()}).status_code == 403
    assert cargado.put(f"{API}/config", json={"dias_aviso": 30, "dias_programacion": 15, "correo_dia": 0, "correo_hora": 7}).status_code == 403
    with en_empresa("servigpoder") as s:
        assert s.query(ArmCita).count() == 1


def test_revisar_solo_el_puesto_exacto(cargado, base):
    """Configurable: por ubicación (57-4 cubre a 57A y 57-Z) o por puesto (solo 57-4)."""
    conf = {"dias_aviso": 30, "dias_programacion": 15, "correo_dia": 0, "correo_hora": 7}
    c = cargado.get(f"{API}/config/alcances").json()["data"]
    assert (c["ubicacion"]["personas"], c["puesto"]["personas"], c["sin_puesto"]) == (4, 1, 0)
    assert cargado.put(f"{API}/config", json={**conf, "alcance": "otro"}).status_code == 422
    assert cargado.put(f"{API}/config", json={**conf, "alcance": "puesto"}).json()["data"]["alcance"] == "puesto"
    assert _estados(cargado) == {"101": "vigente"}  # 57A y 57-Z no tienen arma propia
    cap = "/api/capacidad/maestros/puestos"
    r = cargado.get(cap).json()
    puestos = {p["codigo"]: p for p in r["data"]}
    assert r["meta"]["extra"]["alcance_arma"] == "puesto" and puestos["57-4"]["exige_examen"] and not puestos["57A"]["exige_examen"]
    # Si a 57A le llega su propia arma, se revisa; «Lleva arma: sí» solo agrega ese puesto
    _subir(cargado, "armas", _armas(*ARMAS, ("ARM-008", "S8", "CALI", "57 A", "BALCONES", "RONDA")))
    assert set(_estados(cargado)) == {"101", "102"}
    cargado.patch(f"{cap}/{puestos['57-Z']['id']}", json={"lleva_arma": "si"})
    assert set(_estados(cargado)) == {"101", "102", "103"}
    cargado.patch(f"{cap}/{puestos['57-4']['id']}", json={"lleva_arma": "no"})
    assert set(_estados(cargado)) == {"102", "103"}


def test_arma_sin_puesto_exacto_cuenta_para_toda_la_ubicacion(cargado, base):
    conf = {"dias_aviso": 30, "dias_programacion": 15, "correo_dia": 0, "correo_hora": 7, "alcance": "puesto"}
    cargado.put(f"{API}/config", json=conf)
    _subir(cargado, "armas", _armas(("ARM-1", "A", "CALI", None, "BALCONES", "PUERTA 57A"), ("ARM-3", "C", "CALI", None, "LA NUBIA 1", "RONDA")))
    armas = {a["codigo"]: a for a in cargado.get(f"{API}/armas").json()["data"]}
    cargado.post(f"{API}/armas/confirmar", json={"ids": [a["id"] for a in armas.values()]})
    # Solo se sabe la ubicación: nadie se queda sin revisar, y queda en la lista por precisar. La 3 tiene un solo puesto: no hace falta
    assert set(_estados(cargado)) == {"101", "102", "103", "107"}
    r = cargado.get(f"{API}/armas?estado=sin_puesto").json()
    assert [a["codigo"] for a in r["data"]] == ["ARM-1"] and r["meta"]["extra"]["sin_puesto"] == 1
    assert cargado.get(f"{API}/tablero").json()["data"]["armas"]["sin_puesto"] == 1
    url, ubi = f"{API}/armas/{armas['ARM-1']['id']}", r["data"][0]["ubicacion"]["id"]
    opciones = cargado.get(f"{url}/puestos?ubicacion_id={ubi}").json()["data"]
    assert opciones[0]["codigo"] == "57A" and len(opciones) == 4  # primero el que se parece al lugar del archivo
    assert cargado.put(url, json={"ubicacion_id": ubi, "puesto_id": base["90"].id}).status_code == 422
    assert cargado.put(url, json={"ubicacion_id": ubi, "puesto_id": opciones[0]["id"]}).json()["data"]["puesto"] == "57A"
    assert set(_estados(cargado)) == {"102"}
    # La próxima carga del archivo recuerda el puesto
    _subir(cargado, "armas", _armas(("ARM-1", "A", "CALI", None, "BALCONES", "PUERTA 57A")))
    assert cargado.get(f"{API}/armas").json()["data"][0]["puesto"] == "57A"
    # Con un PODER cuyo puesto no existe, primero salen los de código más cercano, no los de nombre parecido
    _subir(cargado, "armas", _armas(("ARM-7", "Q", "PASTO", "257 12 B", "COMFAMILIAR", "PUESTO 257-10")))
    q = cargado.get(f"{API}/armas").json()["data"][0]
    opciones = cargado.get(f"{API}/armas/{q['id']}/puestos?ubicacion_id={q['ubicacion']['id']}").json()["data"]
    assert [p["codigo"] for p in opciones] == ["257-12A", "257-10"]
