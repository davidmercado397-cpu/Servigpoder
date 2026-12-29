"""Contratos, exámenes y agendamientos."""

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.apps.armados.models import AGENDADA, APTO, ARCHIVO, CANCELADA, NO_ASISTIO, PLATAFORMA, ArmCita, ArmContrato, ArmExamen
from app.apps.armados.services.cruce import un_anio_despues

# Un resultado puesto a mano y el mismo examen en el archivo de Simetric pueden diferir unos días (expedición)
MISMO_EXAMEN = 10


def cargar_contratos(db: Session, filas: list[dict]) -> dict:
    antes = set(db.scalars(select(ArmContrato.cedula)))
    db.execute(delete(ArmContrato))
    db.add_all(ArmContrato(**f) for f in filas)
    ahora = {f["cedula"] for f in filas}
    return {"contratos": len(ahora), "nuevos": len(ahora - antes) if antes else 0, "retirados": len(antes - ahora)}


def nuevo_examen(cedula: str, nombre: str, fecha: date, resultado: str, **otros) -> ArmExamen:
    return ArmExamen(cedula=cedula, nombre=nombre, fecha=fecha, resultado=resultado,
                     vence=un_anio_despues(fecha) if resultado == APTO else None, **otros)


def cerrar_cita(c: ArmCita, estado: str, examen: ArmExamen | None = None) -> None:
    c.estado, c.resuelto_en = estado, datetime.now(timezone.utc)
    c.examen_id = examen.id if examen else None


def cargar_examenes(db: Session, filas: list[dict], usuario_id: int | None) -> dict:
    """Suma los exámenes del archivo a la historia (no borra nada) y cierra las citas que ya tienen resultado. Las órdenes
    pendientes entran como citas."""
    por_cedula: dict[str, list[ArmExamen]] = defaultdict(list)
    for e in db.scalars(select(ArmExamen)):
        por_cedula[e.cedula].append(e)
    citas: dict[str, list[ArmCita]] = defaultdict(list)
    for c in db.scalars(select(ArmCita)):
        citas[c.cedula].append(c)
    r = {"nuevos": 0, "actualizados": 0, "aptos": 0, "no_aptos": 0, "pendientes": 0, "suspendidos": 0, "citas_cerradas": 0, "sin_fecha": 0}
    for f in filas:
        if f["resultado"]:
            if f["fecha"] is None:
                r["sin_fecha"] += 1
                continue
            r["aptos" if f["resultado"] == APTO else "no_aptos"] += 1
            e = next((x for x in por_cedula[f["cedula"]] if x.resultado == f["resultado"] and abs((x.fecha - f["fecha"]).days) <= MISMO_EXAMEN), None)
            if e is None:
                e = nuevo_examen(f["cedula"], f["nombre"], f["fecha"], f["resultado"], origen=ARCHIVO, creado_por=usuario_id)
                db.add(e)
                por_cedula[f["cedula"]].append(e)
                r["nuevos"] += 1
            elif e.certificado != f["certificado"] or e.fecha != f["fecha"]:
                r["actualizados"] += 1
            # El certificado de Simetric manda sobre lo digitado
            e.fecha, e.vence = f["fecha"], un_anio_despues(f["fecha"]) if f["resultado"] == APTO else None
            e.sede, e.orden, e.certificado = f["sede"], f["orden"], f["certificado"]
            db.flush()
            for c in citas[f["cedula"]]:
                if c.estado == AGENDADA and f["fecha"] >= min(c.fecha, c.creado_en.date() if c.creado_en else c.fecha):
                    cerrar_cita(c, f["resultado"], e)
                    r["citas_cerradas"] += 1
        elif f["estado"] == "PENDIENTE" and f["cita"]:
            r["pendientes"] += 1
            propias = citas[f["cedula"]]
            ya = any(c.estado == AGENDADA or (c.origen == ARCHIVO and c.orden == f["orden"]) for c in propias)
            if not ya and not any(x.fecha >= f["cita"] for x in por_cedula[f["cedula"]]):
                c = ArmCita(cedula=f["cedula"], nombre=f["nombre"], fecha=f["cita"], hora=f["hora"], sede=f["sede"], orden=f["orden"], nota="",
                            estado=AGENDADA, origen=ARCHIVO, creado_por=usuario_id, creado_en=datetime.now(timezone.utc))
                db.add(c)
                propias.append(c)
        elif f["estado"] == "SUSPENDIDO":
            r["suspendidos"] += 1
            for c in citas[f["cedula"]]:
                if c.estado == AGENDADA and c.origen == ARCHIVO and c.orden == f["orden"]:
                    cerrar_cita(c, CANCELADA)
    db.flush()
    return r


def registrar_resultado(db: Session, c: ArmCita, resultado: str, fecha: date, certificado: str, usuario_id: int) -> None:
    """Apto o no apto crea el examen; no asistió deja a la persona otra vez por agendar."""
    if resultado == NO_ASISTIO:
        cerrar_cita(c, NO_ASISTIO)
        return
    e = db.scalar(select(ArmExamen).where(ArmExamen.cedula == c.cedula, ArmExamen.resultado == resultado,
                                          ArmExamen.fecha >= fecha - timedelta(days=MISMO_EXAMEN), ArmExamen.fecha <= fecha + timedelta(days=MISMO_EXAMEN)))
    if e is None:
        e = nuevo_examen(c.cedula, c.nombre, fecha, resultado, sede=c.sede, orden=c.orden, certificado=certificado, origen=PLATAFORMA, creado_por=usuario_id)
        db.add(e)
        db.flush()
    cerrar_cita(c, resultado, e)


def reabrir(db: Session, c: ArmCita) -> None:
    """Deshace un resultado mal puesto: borra el examen que nació de esta cita (no el que vino de Simetric)."""
    e = db.get(ArmExamen, c.examen_id) if c.examen_id else None
    c.estado, c.examen_id, c.resuelto_en = AGENDADA, None, None
    db.flush()
    if e is not None and e.origen == PLATAFORMA:
        db.delete(e)
