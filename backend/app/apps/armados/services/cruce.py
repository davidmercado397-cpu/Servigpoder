"""El cruce: arma → ubicación → personas programadas → contrato activo → examen.

Regla de familia: si una ubicación tiene un arma (o alguno de sus puestos se marcó «lleva arma» en Capacidad operativa),
todos los puestos de esa ubicación exigen el examen, menos los que se marcaron «no». Cuenta cualquiera con turno ahí,
incluidos los relevos. La base comercial y la programación se leen en vivo de Capacidad operativa.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.apps.armados.models import AGENDADA, APTO, ASIGNADA, NO_APTO, ArmArma, ArmCita, ArmConfig, ArmContrato, ArmExamen
from app.apps.armados.services.lectura import cedula as limpiar_cedula
from app.apps.capacidad.models import ProgramacionCarga, ProgramacionDia, ProgramacionFila, Puesto, Ubicacion
from app.apps.capacidad.models.maestros import TRABAJO
from app.apps.capacidad.models.programacion import DESCONOCIDO
from app.apps.capacidad.services.codigos import canonico

ZONA = ZoneInfo("America/Bogota")
SIN_EXAMEN, VENCIDO, POR_VENCER, VIGENTE = "sin_examen", "vencido", "por_vencer", "vigente"
# De lo más urgente a lo menos
ESTADOS = {NO_APTO: "No apto", VENCIDO: "Vencido", SIN_EXAMEN: "Sin examen", POR_VENCER: "Por vencer", VIGENTE: "Vigente"}
ORDEN = {e: i for i, e in enumerate(ESTADOS)}


def hoy_colombia() -> date:
    return datetime.now(ZONA).date()


def configuracion(db: Session, crear: bool = False) -> ArmConfig:
    """La guardada o, si nadie la ha tocado, la de fábrica (consultarla no la crea)."""
    c = db.get(ArmConfig, 1)
    if c is None:
        c = ArmConfig(id=1, dias_aviso=30, dias_programacion=15, correos="", correo_activo=False, correo_dia=0, correo_hora=7)
        if crear:
            db.add(c)
    return c


def un_anio_despues(f: date) -> date:
    try:
        return f.replace(year=f.year + 1)
    except ValueError:  # 29 de febrero
        return date(f.year + 1, 2, 28)


@dataclass
class Exigencia:
    """Qué ubicaciones exigen el examen y qué puestos quedaron por fuera a mano."""

    ubicaciones: set[int]
    armas: Counter
    exentos: set[int]

    def aplica(self, ubicacion_id: int | None, puesto_id: int | None) -> bool:
        return ubicacion_id in self.ubicaciones and puesto_id not in self.exentos


def exigencia(db: Session) -> Exigencia:
    armas = Counter(db.scalars(select(ArmArma.ubicacion_id).where(
        ArmArma.activa.is_(True), ArmArma.estado == ASIGNADA, ArmArma.ubicacion_id.is_not(None))))
    marcados = db.execute(select(Puesto.id, Puesto.ubicacion_id, Puesto.lleva_arma, Puesto.activo).where(Puesto.lleva_arma.is_not(None))).all()
    return Exigencia(set(armas) | {u for _, u, si, activo in marcados if si and activo}, armas, {p for p, _, si, _ in marcados if not si})


@dataclass
class Programacion:
    desde: date | None = None
    hasta: date | None = None
    cargada_en: datetime | None = None
    fechas: dict[int, list[date]] = field(default_factory=dict)  # carga → fechas que se toman de ella


def programacion_vigente(db: Session, hoy: date, dias_atras: int) -> Programacion:
    """La programación desde hace `dias_atras` en adelante; cada fecha se toma de la última carga que la trae. Si no hay
    nada tan reciente, la última carga completa (el tablero avisa que está vieja)."""
    cargas = list(db.scalars(select(ProgramacionCarga).order_by(ProgramacionCarga.id.desc())))
    if not cargas:
        return Programacion()
    desde = hoy - timedelta(days=dias_atras)
    vivas = [c for c in cargas if c.hasta >= desde]
    if not vivas:
        ultima = max(cargas, key=lambda c: (c.hasta, c.id))
        vivas, desde = [c for c in cargas if c.hasta >= ultima.desde], ultima.desde
    p = Programacion(cargada_en=max(c.cargado_en for c in vivas))
    tomadas: set[date] = set()
    for c in vivas:
        dias = [d for d in (c.desde + timedelta(days=i) for i in range((c.hasta - c.desde).days + 1)) if d >= desde and d not in tomadas]
        if dias:
            p.fechas[c.id] = dias
            tomadas.update(dias)
    p.desde, p.hasta = min(tomadas), max(tomadas)
    return p


def _examenes(db: Session) -> dict[str, ArmExamen]:
    """El último examen de cada persona: es el que vale (un «no apto» posterior anula el certificado anterior)."""
    ultimo: dict[str, ArmExamen] = {}
    for e in db.scalars(select(ArmExamen).order_by(ArmExamen.fecha, ArmExamen.id)):
        ultimo[e.cedula] = e
    return ultimo


def estado_examen(e: ArmExamen | None, hoy: date, dias_aviso: int) -> str:
    if e is None:
        return SIN_EXAMEN
    if e.resultado != APTO or e.vence is None:
        return NO_APTO
    if e.vence < hoy:
        return VENCIDO
    return POR_VENCER if e.vence <= hoy + timedelta(days=dias_aviso) else VIGENTE


def evaluar(db: Session, hoy: date | None = None) -> tuple[list[dict], Programacion]:
    """Una ficha por persona con turno en un puesto que exige el examen, de lo más urgente a lo menos."""
    hoy = hoy or hoy_colombia()
    conf = configuracion(db)
    exige = exigencia(db)
    prog = programacion_vigente(db, hoy, conf.dias_programacion)
    ubicaciones = {u.id: u for u in db.scalars(select(Ubicacion))}
    por_codigo = {canonico(u.codigo): u.id for u in ubicaciones.values()}
    puestos = {p.id: p for p in db.scalars(select(Puesto))}

    # cédula → puesto → turnos
    turnos: dict[str, dict[tuple, int]] = defaultdict(lambda: defaultdict(int))
    nombres: dict[str, str] = {}
    for carga_id, fechas in prog.fechas.items():
        filas = db.execute(
            select(ProgramacionFila.cedula, ProgramacionFila.nombre, ProgramacionFila.puesto_id, ProgramacionFila.puesto_siesa,
                   ProgramacionFila.puesto_descripcion, ProgramacionFila.ubicacion_siesa, ProgramacionFila.centro_operacion, func.count())
            .join(ProgramacionDia, ProgramacionDia.fila_id == ProgramacionFila.id)
            .where(ProgramacionFila.carga_id == carga_id, ProgramacionDia.fecha >= min(fechas), ProgramacionDia.fecha <= max(fechas),
                   ProgramacionDia.fecha.in_(fechas), ProgramacionDia.clase.in_((TRABAJO, DESCONOCIDO)))
            .group_by(ProgramacionFila.id, ProgramacionFila.cedula, ProgramacionFila.nombre, ProgramacionFila.puesto_id, ProgramacionFila.puesto_siesa,
                      ProgramacionFila.puesto_descripcion, ProgramacionFila.ubicacion_siesa, ProgramacionFila.centro_operacion)).all()
        for ced, nombre, puesto_id, siesa, desc, ubi_siesa, centro, n in filas:
            p = puestos.get(puesto_id)
            # Un puesto sin equivalencia igual cuenta por su ubicación (el PODER de SIESA)
            ubicacion_id = p.ubicacion_id if p else por_codigo.get(canonico(ubi_siesa))
            if not exige.aplica(ubicacion_id, puesto_id):
                continue
            ced = limpiar_cedula(ced)
            nombres[ced] = nombre
            clave = (p.codigo if p else siesa, p.descripcion if p else desc, ubicacion_id, (p.ciudad if p else None) or centro or "")
            turnos[ced][clave] += n

    contratos = {c.cedula: c for c in db.scalars(select(ArmContrato))}
    examenes = _examenes(db)
    citas = {c.cedula: c for c in db.scalars(select(ArmCita).where(ArmCita.estado == AGENDADA).order_by(ArmCita.fecha.desc()))}
    out = []
    for ced, por_puesto in turnos.items():
        lista = [{"puesto": cod, "descripcion": desc, "ubicacion": ubicaciones[u].codigo, "cliente": ubicaciones[u].nombre, "ciudad": ciu, "turnos": n}
                 for (cod, desc, u, ciu), n in sorted(por_puesto.items(), key=lambda x: -x[1])]
        con, e, cita = contratos.get(ced), examenes.get(ced), citas.get(ced)
        out.append({
            "cedula": ced, "nombre": con.nombre if con else nombres[ced], "cargo": con.cargo if con else "",
            # Sin el archivo de contratos no se puede decir que falte
            "contrato": con is not None if contratos else None, "contrato_hasta": con.hasta.isoformat() if con and con.hasta else None,
            "puestos": lista, "ciudad": lista[0]["ciudad"], "cliente": lista[0]["cliente"], "ubicacion": lista[0]["ubicacion"],
            "estado": estado_examen(e, hoy, conf.dias_aviso), "examen": e.fecha.isoformat() if e else None,
            "vence": e.vence.isoformat() if e and e.vence else None, "dias": (e.vence - hoy).days if e and e.vence else None,
            "cita": cita_out(cita, hoy) if cita else None})
    out.sort(key=lambda x: (ORDEN[x["estado"]], x["dias"] if x["dias"] is not None else 0, x["nombre"]))
    return out, prog


def cita_out(c: ArmCita, hoy: date) -> dict:
    return {"id": c.id, "cedula": c.cedula, "nombre": c.nombre, "fecha": c.fecha.isoformat(), "hora": c.hora, "sede": c.sede, "nota": c.nota,
            "estado": c.estado, "origen": c.origen,
            # Ya pasó y nadie ha dicho cómo le fue
            "sin_resultado": c.estado == AGENDADA and c.fecha < hoy}


def filtrar(personas: list[dict], estado: str = "", ciudad: str = "", ubicacion: str = "", q: str = "", cita: str = "", contrato: str = "") -> list[dict]:
    q = q.strip().upper()
    estados = set(estado.split(",")) if estado else set()
    return [p for p in personas
            if (not estados or p["estado"] in estados) and (not ciudad or p["ciudad"] == ciudad)
            and (not ubicacion or any(x["ubicacion"] == ubicacion for x in p["puestos"]))
            and (not q or q in p["nombre"].upper() or q in p["cedula"] or any(q in x["cliente"].upper() or q == x["puesto"].upper() for x in p["puestos"]))
            and (not cita or (cita == "si") == (p["cita"] is not None))
            and (not contrato or (contrato == "no" and p["contrato"] is False))]


def resumen(personas: list[dict]) -> dict:
    por = {"ciudad": defaultdict(Counter), "cliente": defaultdict(Counter)}
    for p in personas:
        por["ciudad"][p["ciudad"] or "Sin ciudad"][p["estado"]] += 1
        por["cliente"][(p["ubicacion"], p["cliente"])][p["estado"]] += 1
    urgente = lambda c: -(c[NO_APTO] + c[VENCIDO] + c[SIN_EXAMEN])  # noqa: E731
    total = Counter(p["estado"] for p in personas)
    return {
        "personas": len(personas), "estados": {e: total[e] for e in ESTADOS}, "agendados": sum(1 for p in personas if p["cita"]),
        "sin_contrato": sum(1 for p in personas if p["contrato"] is False),
        "ciudades": [{"ciudad": k, "total": sum(c.values()), **{e: c[e] for e in ESTADOS}} for k, c in sorted(por["ciudad"].items(), key=lambda x: (urgente(x[1]), x[0]))],
        "clientes": [{"ubicacion": k[0], "cliente": k[1], "total": sum(c.values()), **{e: c[e] for e in ESTADOS}}
                     for k, c in sorted(por["cliente"].items(), key=lambda x: (urgente(x[1]), x[0]))]}
