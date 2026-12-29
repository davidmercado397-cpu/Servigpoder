"""Resumen semanal por correo: sin examen vigente, no aptos y próximos a vencer, con el Excel completo adjunto."""

import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from html import escape
from io import BytesIO

import xlsxwriter
from sqlalchemy import or_, update
from sqlalchemy.orm import Session

from app.apps.armados.models import NO_APTO, ArmConfig, ArmEnvio
from app.apps.armados.services.cruce import (
    ESTADOS, POR_VENCER, SIN_VIGENTE, ZONA, Programacion, configuracion, evaluar, hoy_colombia, resumen,
)
from app.core import correo

CORREO = re.compile(r"[^@\s,;<>]+@[^@\s,;<>]+\.[A-Za-z]{2,}")
MAX_FILAS = 150  # por tabla dentro del correo; el Excel lleva todo
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def separar(correos: str) -> list[str]:
    """Destinatarios escritos con coma, punto y coma, espacio o salto de línea. Lanza ValueError si alguno no es válido."""
    lista = list(dict.fromkeys(c for c in re.split(r"[,;\s]+", correos) if c))
    malo = next((c for c in lista if not CORREO.fullmatch(c)), None)
    if malo:
        raise ValueError(f"El correo «{malo}» no es válido")
    return lista


def _f(iso: str | None) -> str:
    return "/".join(reversed(iso.split("-"))) if iso else ""


def excel(personas: list[dict]) -> bytes:
    buf = BytesIO()
    libro = xlsxwriter.Workbook(buf, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    hoja = libro.add_worksheet("Validación Simetric")
    titulo = libro.add_format({"bold": True, "bg_color": "#0f2d5c", "font_color": "#ffffff", "border": 1})
    fecha = libro.add_format({"num_format": "dd/mm/yyyy"})
    colores = {e: libro.add_format({"bg_color": c}) for e, c in
               ((NO_APTO, "#fecaca"), (SIN_VIGENTE, "#fee2e2"), (POR_VENCER, "#fde68a"), ("vigente", "#dcfce7"))}
    columnas = [("Estado", 19), ("Cédula", 14), ("Nombre", 38), ("Cargo", 24), ("Ciudad", 16), ("PODER", 11), ("Cliente", 40), ("Puesto", 44),
                ("Otros puestos con arma", 40), ("Último examen", 14), ("Vence", 12), ("Días", 8), ("Cita", 12), ("Contrato activo", 15)]
    for j, (t, ancho) in enumerate(columnas):
        hoja.write_string(0, j, t, titulo)
        hoja.set_column(j, j, ancho)

    def poner_fecha(i: int, j: int, iso: str | None) -> None:
        if iso:
            hoja.write_datetime(i, j, datetime.fromisoformat(iso), fecha)

    for i, p in enumerate(personas, start=1):
        u = p["puestos"][0]
        hoja.write_string(i, 0, ESTADOS[p["estado"]], colores[p["estado"]])
        for j, v in ((1, p["cedula"]), (2, p["nombre"]), (3, p["cargo"]), (4, p["ciudad"]), (5, u["puesto"]), (6, u["cliente"]), (7, u["descripcion"]),
                     (8, "; ".join(f"{x['puesto']} {x['cliente']}" for x in p["puestos"][1:])),
                     (13, "" if p["contrato"] is None else "Sí" if p["contrato"] else "NO")):
            hoja.write_string(i, j, v or "")
        poner_fecha(i, 9, p["examen"])
        poner_fecha(i, 10, p["vence"])
        if p["dias"] is not None:
            hoja.write_number(i, 11, p["dias"])
        poner_fecha(i, 12, p["cita"]["fecha"] if p["cita"] else None)
    hoja.freeze_panes(1, 3)
    hoja.autofilter(0, 0, max(1, len(personas)), len(columnas) - 1)
    libro.close()
    return buf.getvalue()


def _tabla(titulo: str, filas: list[list[str]], columnas: list[str]) -> str:
    if not filas:
        return ""
    celda = "padding:5px 8px;border-bottom:1px solid #edf0f4;text-align:left"
    cab = "".join(f'<th style="{celda};background:#eef2f7">{c}</th>' for c in columnas)
    cuerpo = "".join("<tr>" + "".join(f'<td style="{celda}">{escape(str(v))}</td>' for v in f) + "</tr>" for f in filas[:MAX_FILAS])
    mas = f'<p style="font-size:12px;color:#6b7280">… y {len(filas) - MAX_FILAS} más en el Excel adjunto.</p>' if len(filas) > MAX_FILAS else ""
    return (f'<h3 style="margin:18px 0 6px;font-size:15px">{escape(titulo)} ({len(filas)})</h3>'
            f'<table style="border-collapse:collapse;font-size:12px;width:100%"><thead><tr>{cab}</tr></thead><tbody>{cuerpo}</tbody></table>{mas}')


def _cuerpo(personas: list[dict], prog: Programacion, conf: ArmConfig, r: dict) -> str:
    def fila(p: dict) -> list[str]:
        return [p["nombre"], p["cedula"], f"{p['puestos'][0]['puesto']} · {p['cliente']}", p["ciudad"], _f(p["vence"]),
                "" if p["dias"] is None else str(p["dias"]), _f(p["cita"]["fecha"]) if p["cita"] else "—"]

    de = lambda e: [fila(p) for p in personas if p["estado"] == e]  # noqa: E731
    vencidos = [fila(p) for p in personas if p["estado"] == SIN_VIGENTE and p["vence"]]
    nunca = Counter((p["ubicacion"], p["cliente"]) for p in personas if p["estado"] == SIN_VIGENTE and not p["vence"])
    cols = ["Persona", "Cédula", "Puesto", "Ciudad", "Vence", "Días", "Cita"]
    e = r["estados"]
    partes = [f"<p>De <b>{r['personas']}</b> personas programadas en puestos con arma, <b>{e[SIN_VIGENTE]}</b> no tienen examen vigente, <b>{e[NO_APTO]}</b> "
              f"salieron no aptas y a <b>{e[POR_VENCER]}</b> se les vence en los próximos {conf.dias_aviso} días. Hay <b>{r['agendados']}</b> con cita.</p>",
              _tabla("Sin examen vigente: se les venció", vencidos, cols), _tabla("No aptos en puesto armado", de(NO_APTO), cols),
              _tabla(f"Vencen en los próximos {conf.dias_aviso} días", de(POR_VENCER), cols)]
    if nunca:
        filas = [[f"{u} · {c}", n] for (u, c), n in nunca.most_common()]
        partes.append(_tabla("Sin examen vigente: no hay ninguno registrado, por cliente", filas, ["Cliente", "Personas"]))
        partes.append(f"<p>En total son <b>{nunca.total()}</b> personas; el detalle está en el Excel adjunto.</p>")
    if not e[SIN_VIGENTE] and not e[NO_APTO] and not e[POR_VENCER]:
        partes.append("<p>Todos tienen el examen vigente.</p>")
    if prog.hasta:
        partes.append(f'<p style="font-size:12px;color:#6b7280">Programación del {prog.desde:%d/%m/%Y} al {prog.hasta:%d/%m/%Y}.</p>')
    return "".join(partes)


def enviar(db: Session, empresa: str | None, automatico: bool = False) -> ArmEnvio:
    """Arma y envía el resumen a los destinatarios configurados. Siempre queda registrado, salga o no."""
    conf = configuracion(db)
    para = separar(conf.correos)
    envio = ArmEnvio(destinatarios=", ".join(para), automatico=automatico, resumen={}, error="")
    if not para:
        envio.error = "No hay destinatarios configurados"
    else:
        personas, prog = evaluar(db)
        r = resumen(personas)
        envio.resumen = {"personas": r["personas"], "agendados": r["agendados"], **r["estados"]}
        hoy = hoy_colombia()
        html, imagenes = correo.plantilla(db, "Validación Simetric · personal en puestos armados", _cuerpo(personas, prog, conf, r), empresa)
        m = correo.Mensaje(para, f"Validación Simetric: exámenes vencidos y por vencer · {hoy:%d/%m/%Y}", html, imagenes=imagenes,
                           adjuntos={f"validacion_simetric_{hoy:%Y-%m-%d}.xlsx": (excel(personas), XLSX)})
        envio.error = (correo.enviar([m])[0] or "")[:400]
    db.add(envio)
    db.flush()
    return envio


def momento_de_envio(conf: ArmConfig, ahora: datetime) -> datetime:
    """El último día y hora programados (hora de Colombia) que ya pasó."""
    local = ahora.astimezone(ZONA)
    m = local.replace(hour=conf.correo_hora, minute=0, second=0, microsecond=0) - timedelta(days=(local.weekday() - conf.correo_dia) % 7)
    return m if m <= local else m - timedelta(days=7)


def tarea_semanal(db: Session, empresa: str, ahora: datetime | None = None) -> bool:
    """La revisa el servidor cada pocos minutos: envía una sola vez por semana. Si el servidor estaba apagado a la hora,
    lo manda al volver, dentro de las 24 horas siguientes."""
    ahora = ahora or datetime.now(timezone.utc)
    conf = db.get(ArmConfig, 1)
    if conf is None or not conf.correo_activo or not conf.correos.strip() or conf.programado_en is None:
        return False
    momento = momento_de_envio(conf, ahora).astimezone(timezone.utc)
    programado = conf.programado_en if conf.programado_en.tzinfo else conf.programado_en.replace(tzinfo=timezone.utc)
    if momento < programado or ahora - momento > timedelta(hours=24):
        return False
    # Se aparta el envío antes de mandarlo: si hay dos servidores a la vez (un Deploy), solo uno lo envía
    apartado = db.execute(update(ArmConfig).where(ArmConfig.id == 1, or_(ArmConfig.ultimo_envio.is_(None), ArmConfig.ultimo_envio < momento))
                          .values(ultimo_envio=ahora).execution_options(synchronize_session=False))
    db.commit()
    if not apartado.rowcount:
        return False
    enviar(db, empresa, automatico=True)
    db.commit()
    return True
