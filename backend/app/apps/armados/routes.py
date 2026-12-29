"""Validación Simetric: tablero, personal, agendamientos, armas, cargas y correo semanal."""

from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from app.api.deps import DbSession, require
from app.apps.armados.models import (
    AGENDADA, ARMERILLO, ASIGNADA, CANCELADA, MANUAL, PLATAFORMA, POR_PUESTO, POR_RESOLVER, POR_UBICACION, ArmArma, ArmCarga, ArmCita, ArmContrato,
    ArmEnvio, ArmExamen,
)
from app.apps.armados.services import armas as svc_armas
from app.apps.armados.services import correo_semanal, cruce, examenes, lectura
from app.apps.capacidad.models import ProgramacionFila, Puesto, Ubicacion
from app.core import correo
from app.core.auditoria import auditar
from app.core.paginacion import Paginacion, paginar_consulta, paginar_lista
from app.core.rate_limit import limitar
from app.core.respuestas import ApiError, ApiResponse, ok
from app.models import Usuario

router = APIRouter(prefix="/armados", tags=["validación simetric"])
VER, CARGAR, AGENDAR, CONFIGURAR = "armados.ver", "armados.cargar", "armados.agendar", "armados.configurar"
HORA = r"^$|^([01]\d|2[0-3]):[0-5]\d$"


# --- Tablero y personal -------------------------------------------------------------------------------

def _ultimas_cargas(db: DbSession) -> dict[str, dict]:
    ultimas = select(func.max(ArmCarga.id)).group_by(ArmCarga.tipo)
    return {c.tipo: {"archivo": c.archivo, "cargado_en": c.cargado_en, "resumen": c.resumen} for c in db.scalars(select(ArmCarga).where(ArmCarga.id.in_(ultimas)))}


@router.get("/tablero", response_model=ApiResponse[dict])
def tablero(db: DbSession, _=Depends(require(VER))):
    hoy = cruce.hoy_colombia()
    personas, prog = cruce.evaluar(db, hoy)
    armas = dict(db.execute(select(ArmArma.estado, func.count()).where(ArmArma.activa.is_(True)).group_by(ArmArma.estado)).all())
    return ok({
        **cruce.resumen(personas), "hoy": hoy.isoformat(), "dias_aviso": cruce.configuracion(db).dias_aviso,
        "programacion": {"desde": prog.desde, "hasta": prog.hasta, "cargada_en": prog.cargada_en, "vieja": prog.hasta is not None and prog.hasta < hoy},
        "alcance": cruce.configuracion(db).alcance,
        "armas": {"sin_puesto": db.scalar(select(func.count()).select_from(ArmArma).where(cruce.sin_puesto_exacto())) or 0, "total": sum(armas.values()), "asignadas": armas.get(ASIGNADA, 0), "armerillo": armas.get(ARMERILLO, 0), "por_resolver": armas.get(POR_RESOLVER, 0)},
        "citas_sin_resultado": db.scalar(select(func.count()).select_from(ArmCita).where(ArmCita.estado == AGENDADA, ArmCita.fecha < hoy)) or 0,
        "cargas": _ultimas_cargas(db)})


class Filtros:
    def __init__(self, estado: str = Query("", max_length=60), ciudad: str = Query("", max_length=80), ubicacion: str = Query("", max_length=30),
                 q: str = Query("", max_length=100), cita: str = Query("", pattern="^(|si|no)$"), contrato: str = Query("", pattern="^(|no)$")):
        self.valores = {"estado": estado, "ciudad": ciudad, "ubicacion": ubicacion, "q": q, "cita": cita, "contrato": contrato}


@router.get("/personal", response_model=ApiResponse[list[dict]])
def personal(db: DbSession, p: Paginacion, f: Filtros = Depends(), _=Depends(require(VER))):
    personas, _prog = cruce.evaluar(db)
    items, meta = paginar_lista(cruce.filtrar(personas, **f.valores), p)
    return ok(items, **meta, ciudades=sorted({x["ciudad"] for x in personas if x["ciudad"]}),
              clientes=[{"ubicacion": u, "cliente": c} for u, c in sorted({(x["ubicacion"], x["cliente"]) for y in personas for x in y["puestos"]}, key=lambda t: t[1])])


@router.get("/personal/excel", dependencies=[Depends(limitar("exportar", 10, 60))])
def personal_excel(request: Request, db: DbSession, f: Filtros = Depends(), actual: Usuario = Depends(require(VER))):
    personas = cruce.filtrar(cruce.evaluar(db)[0], **f.valores)
    contenido = correo_semanal.excel(personas)
    auditar(db, request, "armados_excel", actual.id, personas=len(personas), filtros={k: v for k, v in f.valores.items() if v})
    db.commit()
    return StreamingResponse(BytesIO(contenido), media_type=correo_semanal.XLSX,
                             headers={"Content-Disposition": f'attachment; filename="validacion_simetric_{cruce.hoy_colombia():%Y-%m-%d}.xlsx"'})


def _examen_out(e: ArmExamen) -> dict:
    return {"id": e.id, "fecha": e.fecha, "vence": e.vence, "resultado": e.resultado, "sede": e.sede, "certificado": e.certificado, "origen": e.origen}


@router.get("/personal/{cedula}", response_model=ApiResponse[dict])
def persona(cedula: str, db: DbSession, _=Depends(require(VER))):
    """Puestos con arma, historia de exámenes y agendamientos de una persona."""
    hoy, ced = cruce.hoy_colombia(), lectura.cedula(cedula)
    ficha = next((x for x in cruce.evaluar(db, hoy)[0] if x["cedula"] == ced), None)
    exs = list(db.scalars(select(ArmExamen).where(ArmExamen.cedula == ced).order_by(ArmExamen.fecha.desc(), ArmExamen.id.desc())))
    citas = list(db.scalars(select(ArmCita).where(ArmCita.cedula == ced).order_by(ArmCita.fecha.desc(), ArmCita.id.desc())))
    con = db.get(ArmContrato, ced)
    if not (ficha or exs or citas or con):
        raise ApiError(404, "Persona no encontrada")
    return ok({"cedula": ced, "nombre": ficha["nombre"] if ficha else con.nombre if con else (exs or citas)[0].nombre, "ficha": ficha,
               "contrato": {"cargo": con.cargo, "centro": con.centro, "ingreso": con.ingreso, "hasta": con.hasta} if con else None,
               "examenes": [_examen_out(e) for e in exs], "citas": [cruce.cita_out(c, hoy) for c in citas]})


# --- Agendamientos y resultados -------------------------------------------------------------------------

class CitasIn(BaseModel):
    cedulas: list[str] = Field(min_length=1, max_length=500)
    fecha: date
    hora: str = Field(default="", pattern=HORA)
    sede: str = Field(default="", max_length=120)
    nota: str = Field(default="", max_length=300)


class CitaEditar(BaseModel):
    fecha: date
    hora: str = Field(default="", pattern=HORA)
    sede: str = Field(default="", max_length=120)
    nota: str = Field(default="", max_length=300)


class ResultadoIn(BaseModel):
    citas: list[int] = Field(min_length=1, max_length=500)
    resultado: Literal["apto", "no_apto", "no_asistio"]
    # Fecha del examen; vacía = la de cada cita
    fecha: date | None = None
    certificado: str = Field(default="", max_length=40)


def _nombre(db: DbSession, ced: str) -> str | None:
    """El nombre de alguien que la plataforma ya conoce (contratos, programación o exámenes)."""
    con = db.get(ArmContrato, ced)
    if con:
        return con.nombre
    return (db.scalar(select(ArmExamen.nombre).where(ArmExamen.cedula == ced).order_by(ArmExamen.id.desc()).limit(1))
            or db.scalar(select(ProgramacionFila.nombre).where(ProgramacionFila.cedula == ced).order_by(ProgramacionFila.id.desc()).limit(1)))


def _no_pasada(fecha: date) -> None:
    if fecha < cruce.hoy_colombia():
        raise ApiError(422, "La fecha de la cita ya pasó")


@router.get("/citas", response_model=ApiResponse[list[dict]])
def citas(db: DbSession, p: Paginacion, vista: str = Query("pendientes", pattern="^(pendientes|sin_resultado|historia)$"),
          q: str = Query("", max_length=100), _=Depends(require(VER))):
    hoy = cruce.hoy_colombia()
    c = select(ArmCita)
    if vista == "historia":
        c = c.where(ArmCita.estado != AGENDADA).order_by(ArmCita.fecha.desc(), ArmCita.id.desc())
    else:
        c = c.where(ArmCita.estado == AGENDADA).order_by(ArmCita.fecha, ArmCita.hora, ArmCita.nombre)
        if vista == "sin_resultado":
            c = c.where(ArmCita.fecha < hoy)
    if q.strip():
        c = c.where(or_(ArmCita.nombre.ilike(f"%{q.strip()}%"), ArmCita.cedula.contains(q.strip()), ArmCita.sede.ilike(f"%{q.strip()}%")))
    items, meta = paginar_consulta(db, c, p)
    return ok([cruce.cita_out(x, hoy) for x in items], **meta)


@router.post("/citas", response_model=ApiResponse[dict], status_code=201)
def agendar(data: CitasIn, request: Request, db: DbSession, actual: Usuario = Depends(require(AGENDAR))):
    """Agenda a una o varias personas. A quien ya tiene una cita abierta no se le crea otra: se reprograma."""
    _no_pasada(data.fecha)
    cedulas = list(dict.fromkeys(lectura.cedula(c) for c in data.cedulas))
    abiertas = {c.cedula: c for c in db.scalars(select(ArmCita).where(ArmCita.estado == AGENDADA, ArmCita.cedula.in_(cedulas)))}
    creadas, omitidas = [], []
    for ced in cedulas:
        nombre = _nombre(db, ced)
        if ced in abiertas or not nombre:
            omitidas.append({"cedula": ced, "nombre": nombre or "", "motivo": f"Ya tiene cita el {abiertas[ced].fecha:%d/%m/%Y}" if ced in abiertas else "No se encontró a la persona"})
            continue
        db.add(ArmCita(cedula=ced, nombre=nombre, fecha=data.fecha, hora=data.hora, sede=data.sede.strip(), nota=data.nota.strip(), orden="",
                       estado=AGENDADA, origen=PLATAFORMA, creado_por=actual.id))
        creadas.append(ced)
    if creadas:
        auditar(db, request, "armados_agendados", actual.id, cedulas=creadas, fecha=data.fecha.isoformat(), sede=data.sede)
    db.commit()
    return ok({"creadas": len(creadas), "omitidas": omitidas})


def _cita_abierta(db: DbSession, cita_id: int) -> ArmCita:
    c = db.get(ArmCita, cita_id)
    if c is None:
        raise ApiError(404, "Agendamiento no encontrado")
    if c.estado != AGENDADA:
        raise ApiError(409, "Ese agendamiento ya tiene resultado o está cancelado")
    return c


@router.post("/citas/resultado", response_model=ApiResponse[dict])
def resultado(data: ResultadoIn, request: Request, db: DbSession, actual: Usuario = Depends(require(AGENDAR))):
    """Confirma cómo les fue a los agendados. Apto renueva el examen por un año."""
    hoy = cruce.hoy_colombia()
    lista = [_cita_abierta(db, i) for i in dict.fromkeys(data.citas)]
    for c in lista:
        fecha = data.fecha or c.fecha
        if fecha > hoy:
            raise ApiError(422, f"{c.nombre}: la fecha del examen ({fecha:%d/%m/%Y}) todavía no llega")
        examenes.registrar_resultado(db, c, data.resultado, fecha, data.certificado.strip() if len(lista) == 1 else "", actual.id)
    auditar(db, request, "armados_resultado", actual.id, resultado=data.resultado, cedulas=[c.cedula for c in lista], fecha=data.fecha.isoformat() if data.fecha else None)
    db.commit()
    return ok({"registrados": len(lista)})


@router.put("/citas/{cita_id}", response_model=ApiResponse[dict])
def reprogramar(cita_id: int, data: CitaEditar, request: Request, db: DbSession, actual: Usuario = Depends(require(AGENDAR))):
    c = _cita_abierta(db, cita_id)
    _no_pasada(data.fecha)
    antes = c.fecha
    c.fecha, c.hora, c.sede, c.nota = data.fecha, data.hora, data.sede.strip(), data.nota.strip()
    auditar(db, request, "armados_reprogramado", actual.id, cedula=c.cedula, antes=antes.isoformat(), ahora=c.fecha.isoformat())
    db.commit()
    return ok(cruce.cita_out(c, cruce.hoy_colombia()))


@router.post("/citas/{cita_id}/cancelar", response_model=ApiResponse[dict])
def cancelar(cita_id: int, request: Request, db: DbSession, actual: Usuario = Depends(require(AGENDAR))):
    c = _cita_abierta(db, cita_id)
    examenes.cerrar_cita(c, CANCELADA)
    auditar(db, request, "armados_cita_cancelada", actual.id, cedula=c.cedula, fecha=c.fecha.isoformat())
    db.commit()
    return ok(cruce.cita_out(c, cruce.hoy_colombia()))


@router.post("/citas/{cita_id}/deshacer", response_model=ApiResponse[dict])
def deshacer(cita_id: int, request: Request, db: DbSession, actual: Usuario = Depends(require(AGENDAR))):
    """Un resultado mal puesto: la cita vuelve a quedar abierta."""
    c = db.get(ArmCita, cita_id)
    if c is None or c.estado == AGENDADA:
        raise ApiError(409, "Ese agendamiento no tiene un resultado para deshacer")
    if db.scalar(select(ArmCita.id).where(ArmCita.cedula == c.cedula, ArmCita.estado == AGENDADA)):
        raise ApiError(409, f"{c.nombre} ya tiene otra cita abierta")
    auditar(db, request, "armados_resultado_deshecho", actual.id, cedula=c.cedula, resultado=c.estado)
    examenes.reabrir(db, c)
    db.commit()
    return ok(cruce.cita_out(c, cruce.hoy_colombia()))


class ExamenIn(BaseModel):
    cedula: str = Field(min_length=4, max_length=30)
    fecha: date
    resultado: Literal["apto", "no_apto"]
    sede: str = Field(default="", max_length=120)
    certificado: str = Field(default="", max_length=40)


@router.post("/examenes", response_model=ApiResponse[dict], status_code=201)
def registrar_examen(data: ExamenIn, request: Request, db: DbSession, actual: Usuario = Depends(require(AGENDAR))):
    """Un examen que no pasó por un agendamiento (p. ej. hecho en otro centro)."""
    ced = lectura.cedula(data.cedula)
    nombre = _nombre(db, ced)
    if not nombre:
        raise ApiError(422, "No se encontró a esa persona en los contratos, la programación ni los exámenes")
    if data.fecha > cruce.hoy_colombia():
        raise ApiError(422, "La fecha del examen todavía no llega")
    e = examenes.nuevo_examen(ced, nombre, data.fecha, data.resultado, sede=data.sede.strip(), orden="", certificado=data.certificado.strip(),
                              origen=PLATAFORMA, creado_por=actual.id)
    db.add(e)
    auditar(db, request, "armados_examen", actual.id, cedula=ced, fecha=data.fecha.isoformat(), resultado=data.resultado)
    db.commit()
    return ok(_examen_out(e))


@router.delete("/examenes/{examen_id}", response_model=ApiResponse[dict])
def eliminar_examen(examen_id: int, request: Request, db: DbSession, actual: Usuario = Depends(require(AGENDAR))):
    e = db.get(ArmExamen, examen_id)
    if e is None:
        raise ApiError(404, "Examen no encontrado")
    if e.origen != PLATAFORMA:
        raise ApiError(409, "Ese examen viene del archivo de Simetric: no se elimina a mano")
    if db.scalar(select(ArmCita.id).where(ArmCita.examen_id == e.id)):
        raise ApiError(409, "Ese examen salió de un agendamiento: deshaga el resultado desde Agendamientos")
    auditar(db, request, "armados_examen_eliminado", actual.id, cedula=e.cedula, fecha=e.fecha.isoformat(), resultado=e.resultado)
    db.delete(e)
    db.commit()
    return ok({"eliminado": True})


# --- Armas ----------------------------------------------------------------------------------------------

def _ubi(u: Ubicacion | None) -> dict | None:
    return {"id": u.id, "codigo": u.codigo, "nombre": u.nombre, "ciudad": u.ciudad} if u else None


def _arma_out(a: ArmArma) -> dict:
    # Una ubicación que desapareció de la base comercial deja el arma por resolver
    estado = POR_RESOLVER if a.estado == ASIGNADA and a.ubicacion is None else a.estado
    aviso = a.aviso
    if a.estado == ASIGNADA and a.ubicacion is None:
        aviso = "Su ubicación ya no existe en la base comercial"
    elif a.puesto and not a.puesto.activo:
        aviso = f"El puesto {a.puesto.codigo} está inactivo en la base comercial"
    return {"id": a.id, "codigo": a.codigo, "serie": a.serie, "clase": a.clase, "marca": a.marca, "calibre": a.calibre, "tipo_permiso": a.tipo_permiso,
            "vence_permiso": a.vence_permiso, "ciudad": a.ciudad, "poder": a.poder, "cliente": a.cliente, "lugar": a.lugar, "estado": estado,
            "origen": a.origen, "ubicacion": _ubi(a.ubicacion), "puesto": a.puesto.codigo if a.puesto else None, "sugerida": _ubi(a.sugerida), "aviso": aviso}


@router.get("/armas", response_model=ApiResponse[list[dict]])
def armas(db: DbSession, p: Paginacion, estado: str = Query("", pattern="^(|asignada|armerillo|por_resolver|sin_puesto)$"), q: str = Query("", max_length=100),
          _=Depends(require(VER))):
    c = select(ArmArma).outerjoin(Ubicacion, Ubicacion.id == ArmArma.ubicacion_id).where(ArmArma.activa.is_(True)).order_by(ArmArma.codigo, ArmArma.id)
    huerfana = (ArmArma.estado == ASIGNADA) & ArmArma.ubicacion_id.is_(None)
    if estado == POR_RESOLVER:
        c = c.where(or_(ArmArma.estado == POR_RESOLVER, huerfana))
    elif estado == "sin_puesto":
        c = c.where(cruce.sin_puesto_exacto())
    elif estado:
        c = c.where(ArmArma.estado == estado, ~huerfana)
    if q.strip():
        x = f"%{q.strip()}%"
        c = c.where(or_(ArmArma.codigo.ilike(x), ArmArma.serie.ilike(x), ArmArma.cliente.ilike(x), ArmArma.poder.ilike(x), ArmArma.ciudad.ilike(x),
                        Ubicacion.codigo.ilike(x), Ubicacion.nombre.ilike(x)))
    items, meta = paginar_consulta(db, c, p)
    return ok([_arma_out(a) for a in items], **meta, alcance=cruce.configuracion(db).alcance,
              sin_puesto=db.scalar(select(func.count()).select_from(ArmArma).where(cruce.sin_puesto_exacto())) or 0,
              sugeridas=db.scalar(select(func.count()).select_from(ArmArma).where(
                  ArmArma.activa.is_(True), ArmArma.estado == POR_RESOLVER, ArmArma.sugerida_id.is_not(None))) or 0)


@router.get("/ubicaciones", response_model=ApiResponse[list[dict]])
def ubicaciones(db: DbSession, q: str = Query("", max_length=100), _=Depends(require(VER))):
    """Hasta 20 ubicaciones de la base comercial, para decir dónde está un arma."""
    x = f"%{q.strip()}%"
    return ok([_ubi(u) for u in db.scalars(select(Ubicacion).where(or_(Ubicacion.codigo.ilike(x), Ubicacion.nombre.ilike(x)))
                                           .order_by(Ubicacion.codigo.ilike(q.strip()).desc(), Ubicacion.codigo).limit(20))])


class UbicarIn(BaseModel):
    # None = en armerillo
    ubicacion_id: int | None
    # El puesto exacto dentro de la ubicación; None = no se sabe
    puesto_id: int | None = None


class ConfirmarIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=1000)


@router.get("/armas/{arma_id}/puestos", response_model=ApiResponse[list[dict]])
def puestos_del_arma(arma_id: int, db: DbSession, ubicacion_id: int = Query(), _=Depends(require(VER))):
    """Puestos de una ubicación para decir en cuál está el arma; primero los que más se parecen al lugar del archivo."""
    a = db.get(ArmArma, arma_id)
    if a is None:
        raise ApiError(404, "Arma no encontrada")
    return ok([{"id": p.id, "codigo": p.codigo, "descripcion": p.descripcion} for p in svc_armas.puestos_para(db, a, ubicacion_id)])


def _confirmar(a: ArmArma, ubicacion_id: int | None, puesto_id: int | None = None) -> None:
    a.estado, a.origen = ASIGNADA if ubicacion_id else ARMERILLO, MANUAL
    a.ubicacion_id, a.puesto_id, a.sugerida_id, a.aviso = ubicacion_id, puesto_id, None, ""


@router.put("/armas/{arma_id}", response_model=ApiResponse[dict])
def ubicar_arma(arma_id: int, data: UbicarIn, request: Request, db: DbSession, actual: Usuario = Depends(require(CARGAR))):
    a = db.get(ArmArma, arma_id)
    if a is None:
        raise ApiError(404, "Arma no encontrada")
    u = db.get(Ubicacion, data.ubicacion_id) if data.ubicacion_id is not None else None
    if data.ubicacion_id is not None and u is None:
        raise ApiError(404, "Ubicación no encontrada")
    p = db.get(Puesto, data.puesto_id) if data.puesto_id is not None else None
    if data.puesto_id is not None and (p is None or u is None or p.ubicacion_id != u.id):
        raise ApiError(422, "Ese puesto no es de la ubicación elegida")
    _confirmar(a, u.id if u else None, p.id if p else None)
    auditar(db, request, "armados_arma_ubicada", actual.id, serie=a.serie, codigo=a.codigo, ubicacion=u.codigo if u else "armerillo", puesto=p.codigo if p else None)
    db.commit()
    db.refresh(a)
    return ok(_arma_out(a))


@router.post("/armas/confirmar", response_model=ApiResponse[dict])
def confirmar_sugeridas(data: ConfirmarIn, request: Request, db: DbSession, actual: Usuario = Depends(require(CARGAR))):
    """Acepta la ubicación sugerida de varias armas a la vez."""
    lista = [a for a in db.scalars(select(ArmArma).where(ArmArma.id.in_(data.ids))) if a.estado == POR_RESOLVER and a.sugerida_id]
    detalle = {a.codigo or a.serie: a.sugerida.codigo for a in lista}
    for a in lista:
        _confirmar(a, a.sugerida_id)
    auditar(db, request, "armados_armas_confirmadas", actual.id, armas=detalle)
    db.commit()
    return ok({"confirmadas": len(lista)})


# --- Cargas de archivos -----------------------------------------------------------------------------------

LECTORES = {"armas": lectura.armamento, "contratos": lectura.contratos, "examenes": lectura.examenes}


@router.post("/cargas/{tipo}", response_model=ApiResponse[dict], status_code=201, dependencies=[Depends(limitar("armados_carga", 10, 60))])
async def cargar(tipo: Literal["armas", "contratos", "examenes"], request: Request, db: DbSession, archivo: UploadFile = File(...),
                 actual: Usuario = Depends(require(CARGAR))):
    """Procesa el Excel en memoria (no se guarda) y deja los datos al día."""
    nombre = (archivo.filename or "")[:255]
    contenido = await lectura.leer_subida(archivo, xls=tipo == "examenes")

    def procesar() -> dict:
        filas = LECTORES[tipo](contenido)
        if tipo == "armas":
            return svc_armas.cargar(db, filas)
        return examenes.cargar_contratos(db, filas) if tipo == "contratos" else examenes.cargar_examenes(db, filas, actual.id)

    try:
        resumen = await run_in_threadpool(procesar)
    except lectura.ErrorArchivo as e:
        db.rollback()
        raise ApiError(422, str(e), "EXCEL_INVALIDO") from e
    db.add(ArmCarga(tipo=tipo, archivo=nombre, resumen=resumen, usuario_id=actual.id))
    auditar(db, request, f"armados_carga_{tipo}", actual.id, archivo=nombre, **resumen)
    db.commit()
    return ok(resumen)


# --- Configuración y correo ---------------------------------------------------------------------------------

class ConfigIn(BaseModel):
    alcance: Literal["ubicacion", "puesto"] = "ubicacion"
    dias_aviso: int = Field(ge=1, le=180)
    dias_programacion: int = Field(ge=0, le=60)
    correos: str = Field(default="", max_length=2000)
    correo_activo: bool = False
    correo_dia: int = Field(ge=0, le=6)
    correo_hora: int = Field(ge=0, le=23)


def _config_out(c) -> dict:
    proximo = None
    if c.correo_activo and c.correos:
        proximo = correo_semanal.momento_de_envio(c, datetime.now(timezone.utc)) + timedelta(days=7)
    return {"alcance": c.alcance, "dias_aviso": c.dias_aviso, "dias_programacion": c.dias_programacion, "correos": c.correos, "correo_activo": c.correo_activo,
            "correo_dia": c.correo_dia, "correo_hora": c.correo_hora, "proximo_envio": proximo, "correo_configurado": correo.configurado()}


@router.get("/config", response_model=ApiResponse[dict])
def ver_config(db: DbSession, _=Depends(require(VER))):
    return ok(_config_out(cruce.configuracion(db)))


@router.get("/config/alcances", response_model=ApiResponse[dict])
def comparar_alcances(db: DbSession, _=Depends(require(VER))):
    """Cuántas personas se revisarían con cada opción, para decidir antes de cambiarla."""
    out = {}
    for alcance in (POR_UBICACION, POR_PUESTO):
        r = cruce.resumen(cruce.evaluar(db, alcance=alcance)[0])
        out[alcance] = {"personas": r["personas"], **r["estados"]}
    return ok({**out, "sin_puesto": db.scalar(select(func.count()).select_from(ArmArma).where(cruce.sin_puesto_exacto())) or 0})


@router.put("/config", response_model=ApiResponse[dict])
def guardar_config(data: ConfigIn, request: Request, db: DbSession, actual: Usuario = Depends(require(CONFIGURAR))):
    try:
        correos = correo_semanal.separar(data.correos)
    except ValueError as e:
        raise ApiError(422, str(e)) from e
    if data.correo_activo and not correos:
        raise ApiError(422, "Escriba al menos un destinatario para activar el correo semanal")
    c = cruce.configuracion(db, crear=True)
    antes = (c.correo_activo, c.correo_dia, c.correo_hora)
    for k, v in data.model_dump(exclude={"correos"}).items():
        setattr(c, k, v)
    c.correos = ", ".join(correos)
    if c.programado_en is None or antes != (c.correo_activo, c.correo_dia, c.correo_hora):
        c.programado_en = datetime.now(timezone.utc)
    auditar(db, request, "armados_config", actual.id, **data.model_dump())
    db.commit()
    return ok(_config_out(c))


@router.post("/correo/enviar", response_model=ApiResponse[dict], dependencies=[Depends(limitar("armados_correo", 3, 60))])
def enviar_correo(request: Request, db: DbSession, actual: Usuario = Depends(require(CONFIGURAR))):
    """Manda el resumen ahora mismo a los destinatarios configurados."""
    if not cruce.configuracion(db).correos:
        raise ApiError(422, "Primero guarde los destinatarios")
    e = correo_semanal.enviar(db, getattr(request.state, "empresa", None))
    auditar(db, request, "armados_correo", actual.id, destinatarios=e.destinatarios, error=e.error)
    db.commit()
    if e.error:
        raise ApiError(502, f"No se pudo enviar el correo: {e.error}")
    return ok({"destinatarios": e.destinatarios})


@router.get("/correo/envios", response_model=ApiResponse[list[dict]])
def envios(db: DbSession, _=Depends(require(VER))):
    return ok([{"id": e.id, "destinatarios": e.destinatarios, "resumen": e.resumen, "automatico": e.automatico, "error": e.error, "enviado_en": e.enviado_en}
               for e in db.scalars(select(ArmEnvio).order_by(ArmEnvio.id.desc()).limit(20))])
