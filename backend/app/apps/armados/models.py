"""Validación Simetric. Todas las tablas llevan el prefijo `arm_`.

Quién está en una ubicación con arma letal y si tiene vigente el examen (Simetric). La base comercial (ubicaciones y
puestos) y la programación NO se copian: se leen en vivo de las tablas de Capacidad operativa.
"""

from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.apps.capacidad.models.maestros import Puesto, Ubicacion
from app.core.db import BaseEmpresa as Base
from app.models import Usuario

# Dónde está el arma
ASIGNADA, ARMERILLO, POR_RESOLVER = "asignada", "armerillo", "por_resolver"
# De dónde salió la ubicación del arma: del PODER del archivo o confirmada por una persona
POR_PODER, MANUAL = "poder", "manual"

# A quién le exige el examen un arma: a toda su ubicación (57, 57-1, 57A…) o solo a su puesto exacto
POR_UBICACION, POR_PUESTO = "ubicacion", "puesto"

APTO, NO_APTO, NO_ASISTIO, AGENDADA, CANCELADA = "apto", "no_apto", "no_asistio", "agendada", "cancelada"
ARCHIVO, PLATAFORMA = "archivo", "plataforma"


class ArmArma(Base):
    """Un arma del control de armamento. Se reconoce por su número de serie."""

    __tablename__ = "arm_arma"

    id: Mapped[int] = mapped_column(primary_key=True)
    serie: Mapped[str] = mapped_column(String(40), unique=True)
    codigo: Mapped[str] = mapped_column(String(30), default="")  # ARM-001
    clase: Mapped[str] = mapped_column(String(40), default="")
    marca: Mapped[str] = mapped_column(String(60), default="")
    calibre: Mapped[str] = mapped_column(String(30), default="")
    tipo_permiso: Mapped[str] = mapped_column(String(30), default="")
    permiso: Mapped[str] = mapped_column(String(40), default="")
    vence_permiso: Mapped[date | None] = mapped_column(Date, nullable=True)
    ciudad: Mapped[str] = mapped_column(String(80), default="")
    # Tal como viene en el archivo
    poder: Mapped[str] = mapped_column(String(60), default="")
    cliente: Mapped[str] = mapped_column(String(200), default="")
    lugar: Mapped[str] = mapped_column(String(200), default="")
    # PODER + cliente + lugar normalizados cuando se ubicó: si el archivo trae otros, el arma se movió
    clave: Mapped[str] = mapped_column(String(500), default="")
    estado: Mapped[str] = mapped_column(String(15), default=POR_RESOLVER)
    origen: Mapped[str] = mapped_column(String(10), default="")
    ubicacion_id: Mapped[int | None] = mapped_column(ForeignKey("ubicacion.id", ondelete="SET NULL"), nullable=True, index=True)
    puesto_id: Mapped[int | None] = mapped_column(ForeignKey("puesto.id", ondelete="SET NULL"), nullable=True)
    sugerida_id: Mapped[int | None] = mapped_column(ForeignKey("ubicacion.id", ondelete="SET NULL"), nullable=True)
    aviso: Mapped[str] = mapped_column(String(300), default="")
    activa: Mapped[bool] = mapped_column(Boolean, default=True)  # viene en el último archivo cargado

    ubicacion: Mapped[Ubicacion | None] = relationship(foreign_keys=[ubicacion_id], lazy="joined")
    sugerida: Mapped[Ubicacion | None] = relationship(foreign_keys=[sugerida_id], lazy="joined")
    puesto: Mapped[Puesto | None] = relationship(lazy="joined")


class ArmContrato(Base):
    """Contratos activos: cada carga reemplaza la lista completa. No se guarda nada bancario ni de nómina."""

    __tablename__ = "arm_contrato"

    cedula: Mapped[str] = mapped_column(String(30), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(200))
    cargo: Mapped[str] = mapped_column(String(120), default="")
    centro: Mapped[str] = mapped_column(String(80), default="")  # centro de operación (ciudad)
    ingreso: Mapped[date | None] = mapped_column(Date, nullable=True)
    hasta: Mapped[date | None] = mapped_column(Date, nullable=True)


class ArmExamen(Base):
    __tablename__ = "arm_examen"

    id: Mapped[int] = mapped_column(primary_key=True)
    cedula: Mapped[str] = mapped_column(String(30), index=True)
    nombre: Mapped[str] = mapped_column(String(200), default="")
    fecha: Mapped[date] = mapped_column(Date)  # expedición del certificado
    vence: Mapped[date | None] = mapped_column(Date, nullable=True)  # un año después; vacío si no fue apto
    resultado: Mapped[str] = mapped_column(String(10))
    sede: Mapped[str] = mapped_column(String(120), default="")
    orden: Mapped[str] = mapped_column(String(40), default="")
    certificado: Mapped[str] = mapped_column(String(40), default="")
    origen: Mapped[str] = mapped_column(String(12), default=PLATAFORMA)
    creado_por: Mapped[int | None] = mapped_column(ForeignKey(Usuario.id, ondelete="SET NULL"), nullable=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ArmCita(Base):
    """Agendamiento de la renovación del examen."""

    __tablename__ = "arm_cita"

    id: Mapped[int] = mapped_column(primary_key=True)
    cedula: Mapped[str] = mapped_column(String(30), index=True)
    nombre: Mapped[str] = mapped_column(String(200), default="")
    fecha: Mapped[date] = mapped_column(Date, index=True)
    hora: Mapped[str] = mapped_column(String(5), default="")  # HH:MM
    sede: Mapped[str] = mapped_column(String(120), default="")
    nota: Mapped[str] = mapped_column(String(300), default="")
    orden: Mapped[str] = mapped_column(String(40), default="")
    estado: Mapped[str] = mapped_column(String(12), default=AGENDADA, index=True)
    origen: Mapped[str] = mapped_column(String(12), default=PLATAFORMA)
    # El examen que nació del resultado (si la persona fue apta o no apta)
    examen_id: Mapped[int | None] = mapped_column(ForeignKey("arm_examen.id", ondelete="SET NULL"), nullable=True)
    creado_por: Mapped[int | None] = mapped_column(ForeignKey(Usuario.id, ondelete="SET NULL"), nullable=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    resuelto_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ArmCarga(Base):
    """Bitácora de las cargas: qué se subió, cuándo y qué cambió. El archivo no se guarda."""

    __tablename__ = "arm_carga"

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[str] = mapped_column(String(12), index=True)  # armas | contratos | examenes
    archivo: Mapped[str] = mapped_column(String(255))
    resumen: Mapped[dict] = mapped_column(JSON, default=dict)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey(Usuario.id, ondelete="SET NULL"), nullable=True)
    cargado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ArmConfig(Base):
    __tablename__ = "arm_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    dias_aviso: Mapped[int] = mapped_column(Integer, default=30)
    alcance: Mapped[str] = mapped_column(String(10), default=POR_UBICACION, server_default=POR_UBICACION)
    # Programación que cuenta: desde estos días atrás en adelante
    dias_programacion: Mapped[int] = mapped_column(Integer, default=15)
    correos: Mapped[str] = mapped_column(Text, default="")
    correo_activo: Mapped[bool] = mapped_column(Boolean, default=False)
    correo_dia: Mapped[int] = mapped_column(Integer, default=0)  # 0 = lunes … 6 = domingo
    correo_hora: Mapped[int] = mapped_column(Integer, default=7)
    # Solo cuentan los momentos de envío posteriores a cuando se programó
    programado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ultimo_envio: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ArmEnvio(Base):
    __tablename__ = "arm_envio"

    id: Mapped[int] = mapped_column(primary_key=True)
    destinatarios: Mapped[str] = mapped_column(Text, default="")
    resumen: Mapped[dict] = mapped_column(JSON, default=dict)
    automatico: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str] = mapped_column(String(400), default="")
    enviado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
