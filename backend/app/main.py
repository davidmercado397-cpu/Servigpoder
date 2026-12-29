import logging

from fastapi import APIRouter, FastAPI

from app.api.routes import auth, empresas, ia, marca, plataforma, roles, usuarios
from app.apps import APPS
from app.core.config import API_VERSION, get_settings
from app.core.empresas import dependencias_app
from app.core.middleware import registrar_middlewares
from app.core.respuestas import ApiResponse, ok, registrar_manejadores
from app.core.tareas import ciclo_de_vida

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

settings = get_settings()
# OWASP A05: la documentación interactiva solo en desarrollo
docs = not settings.produccion

app = FastAPI(
    title="Plataforma Servigpoder",
    version="0.2.0",
    docs_url="/api/docs" if docs else None,
    redoc_url=None,
    openapi_url="/api/openapi.json" if docs else None,
    lifespan=ciclo_de_vida,
)
registrar_manejadores(app)
registrar_middlewares(app)

api = APIRouter(prefix="/api")
for modulo in (auth, usuarios, roles, plataforma, empresas, marca, ia):
    api.include_router(modulo.router)
# Cada desarrollo publica sus rutas bajo /api/<codigo>, siempre dentro de la empresa elegida
for aplicacion in APPS:
    if aplicacion.router:
        api.include_router(aplicacion.router(), dependencies=dependencias_app(aplicacion.codigo))


@api.get("/health", response_model=ApiResponse[dict], tags=["sistema"])
def health():
    return ok({"status": "ok", "api_version": API_VERSION})


app.include_router(api)
