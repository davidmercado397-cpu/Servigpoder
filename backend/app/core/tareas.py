"""Tareas automáticas de los desarrollos (p. ej. un correo semanal).

Un hilo del propio servidor revisa cada pocos minutos la `tarea` de cada desarrollo en cada empresa que lo tiene
habilitado. La tarea decide si le toca correr y es responsable de no repetirse (puede haber dos servidores a la vez
durante un Deploy). Un error se registra y no detiene las demás ni la plataforma.
"""

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import select

from app.core.db import SessionLocal, engine, traduccion
from app.models import Empresa

log = logging.getLogger("app.tareas")
CADA_SEGUNDOS = 300


def revisar() -> None:
    from app.apps import APPS

    con_tarea = {a.codigo: a.tarea for a in APPS if a.tarea}
    with SessionLocal() as db:
        empresas = [(e.codigo, e.esquema, e.codigos_apps) for e in db.scalars(select(Empresa).where(Empresa.activa.is_(True)))]
    for codigo, esquema, apps in empresas:
        for app_codigo, tarea in con_tarea.items():
            if app_codigo not in apps:
                continue
            try:
                with SessionLocal(bind=engine.execution_options(**traduccion(esquema))) as db:
                    tarea(db, codigo)
            except Exception:  # una tarea que falla no detiene las demás
                log.exception("Falló la tarea de %s en %s", app_codigo, codigo)


def _ciclo(parar: threading.Event) -> None:
    while not parar.wait(CADA_SEGUNDOS):
        try:
            revisar()
        except Exception:
            log.exception("Falló la revisión de tareas")


@asynccontextmanager
async def ciclo_de_vida(_: FastAPI):
    parar = threading.Event()
    if engine.dialect.name != "sqlite":  # las pruebas llaman las tareas directamente
        threading.Thread(target=_ciclo, args=(parar,), name="tareas", daemon=True).start()
    yield
    parar.set()
