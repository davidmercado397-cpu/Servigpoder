from fastapi import APIRouter
from sqlalchemy.orm import Session

from app.core.plataforma import App

PERMISOS: dict[str, tuple[str, str]] = {
    "armados.ver": ("Consulta", "Ver el tablero, el personal armado, los agendamientos y las armas; descargar el Excel"),
    "armados.cargar": ("Archivos", "Subir el control de armamento, los contratos y los exámenes, y decir en qué ubicación está cada arma"),
    "armados.agendar": ("Exámenes", "Agendar renovaciones, registrar resultados (apto, no apto, no asistió) y exámenes"),
    "armados.configurar": ("Configuración", "Días de aviso y destinatarios, día y hora del correo semanal"),
}

ROLES_BASE: dict[str, tuple[str, list[str]]] = {
    "Validación Simetric": ("Validación Simetric: sube los archivos, agenda exámenes, registra resultados y configura el correo", list(PERMISOS)),
    "Consulta Validación Simetric": ("Validación Simetric: solo consulta", ["armados.ver"]),
}


def _router() -> APIRouter:
    from app.apps.armados.routes import router

    return router


def _tarea(db: Session, empresa: str) -> None:
    from app.apps.armados.services.correo_semanal import tarea_semanal

    tarea_semanal(db, empresa)


APP = App(
    codigo="armados",
    nombre="Validación Simetric",
    descripcion="Quién está en un puesto con arma letal y si tiene vigente el examen Simetric: alertas, agendamientos y resultados.",
    icono="crosshair",
    color="#b45309",
    permisos=PERMISOS,
    roles_base=ROLES_BASE,
    router=_router,
    tarea=_tarea,
)
