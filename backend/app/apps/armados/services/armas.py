"""Ubicar cada arma en la base comercial de Capacidad operativa.

El PODER del control de armamento viene escrito de muchas formas ('257 10', '257.10', '47-1 A', '49 J'). Los espacios,
puntos y guiones separan partes del código. Manda el PODER: si existe en la base comercial, el arma queda ahí aunque el cliente
no se parezca (con un aviso). Solo sin PODER, o si ese código no existe, se sugiere por el nombre del cliente y lo confirma una persona; la próxima carga recuerda esa confirmación por el número de serie, salvo que el arma se haya movido
(el archivo trae otro PODER, cliente o lugar).
"""

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.apps.armados.models import ARMERILLO, ASIGNADA, MANUAL, POR_PODER, POR_RESOLVER, ArmArma
from app.apps.armados.services.lectura import normal
from app.apps.capacidad.models import ProgramacionCarga, ProgramacionFila, Puesto, PuestoEquivalencia, Ubicacion
from app.apps.capacidad.services.codigos import canonico
from app.apps.reporte.services.lector import clave_natural

# Palabras que no distinguen a un cliente de otro
VACIAS = set("DE DEL LA LAS EL LOS Y EN A SA SAS LTDA CR CC C R S PH CONJUNTO RESIDENCIAL RESIDENCIDENCIAL CONDOMINIO EDIFICIO PARCELACION "
             "CENTRO COMERCIAL UNIDAD ETAPA CAMPESTRE EMPRESA MUNICIPAL FINCA".split())
ROMANOS = {"I": "1", "II": "2", "III": "3", "IV": "4", "V": "5", "VI": "6", "VII": "7", "VIII": "8"}
SUGERIR_DESDE = 0.5
OTRO_CLIENTE = 0.15  # por debajo, el PODER apunta a un cliente que no se parece al del archivo


def codigo_poder(poder: str) -> str:
    """'257 10', '257.10' y '257-10' → '257-10'; '47 A' → '47-A'."""
    return canonico(re.sub(r"[\s.,_/\\]+", "-", poder.strip()))


def palabras(t: str) -> list[str]:
    return [ROMANOS.get(p, p) for p in re.findall(r"[A-Z0-9Ñ]+", normal(t)) if p not in VACIAS]


def _parecidas(a: str, b: str) -> bool:
    return a == b or (min(len(a), len(b)) >= 5 and not a.isdigit() and SequenceMatcher(None, a, b).ratio() >= 0.85)


@dataclass
class Ubicador:
    ubicaciones: list[Ubicacion]
    por_puesto: dict[str, Puesto] = field(default_factory=dict)
    por_ubicacion: dict[str, Ubicacion] = field(default_factory=dict)
    pesos: dict[str, float] = field(default_factory=dict)
    # Cada nombre con que se conoce la ubicación: el de la base comercial y los que le da SIESA
    nombres_de: dict[int, list[set[str]]] = field(default_factory=dict)

    @classmethod
    def crear(cls, db: Session) -> "Ubicador":
        ubicaciones = list(db.scalars(select(Ubicacion).order_by(Ubicacion.codigo)))
        u = cls(ubicaciones)
        for e in db.scalars(select(PuestoEquivalencia)):
            u.por_puesto[canonico(e.codigo_siesa)] = e.puesto
        for p in db.scalars(select(Puesto)):
            u.por_puesto[canonico(p.codigo)] = p  # el código vigente manda sobre una equivalencia
        for x in ubicaciones:
            c = canonico(x.codigo)
            if c not in u.por_ubicacion or x.codigo == c:
                u.por_ubicacion[c] = x
            u.nombres_de[x.id] = [set(palabras(x.nombre))]
        ultimas = select(ProgramacionCarga.id).order_by(ProgramacionCarga.id.desc()).limit(3).scalar_subquery()
        for codigo, nombre in db.execute(select(ProgramacionFila.ubicacion_siesa, ProgramacionFila.ubicacion_nombre)
                                         .where(ProgramacionFila.carga_id.in_(ultimas)).distinct()):
            x, ps = u.por_ubicacion.get(canonico(codigo)), set(palabras(nombre))
            if x is not None and ps and ps not in u.nombres_de[x.id]:
                u.nombres_de[x.id].append(ps)
        cuenta = Counter(p for ns in u.nombres_de.values() for p in set().union(*ns))
        n = max(1, len(ubicaciones))
        u.pesos = {p: math.log(1 + n / c) for p, c in cuenta.items()}
        return u

    def _peso(self, ps) -> float:
        fuera = math.log(1 + len(self.ubicaciones))
        return sum(self.pesos.get(p, fuera) for p in ps)

    def parecido(self, cliente: str, ciudad: str, u: Ubicacion) -> float:
        """0 a 1: cuánto se parece el cliente del archivo a la ubicación, por el nombre que más se le parezca."""
        q = set(palabras(cliente))
        return max((self._parecido(q, c, ciudad, u) for c in self.nombres_de.get(u.id, [])), default=0.0)

    def _parecido(self, q: set[str], c: set[str], ciudad: str, u: Ubicacion) -> float:
        """Pesan más las palabras raras (APOSTAR) que las comunes (PARQUE)."""
        if not q or not c:
            return 0.0
        comunes = {b for a in q for b in c if _parecidas(a, b)}
        if not comunes:
            return 0.0
        propias = {a for a in q if any(_parecidas(a, b) for b in comunes)}
        w = self._peso(comunes)
        dado = 2 * w / (self._peso(q - propias) + self._peso(c - comunes) + 2 * w)
        contenido = 0.8 * w / min(self._peso(c), self._peso(q - propias) + w)
        # Los números distinguen etapas y torres: LA NUBIA 1 no es LA NUBIA 2
        nq, nc = {x for x in q if x.isdigit()}, {x for x in c if x.isdigit()}
        castigo = 0.25 if nq and nc and not nq & nc else 0
        ciudades = set(palabras(ciudad))
        premio = 0.1 if ciudades and (ciudades & c or ciudades & set(palabras(u.ciudad or ""))) else 0
        return max(0.0, min(1.0, max(dado, contenido) + premio - castigo))

    def sugerir(self, cliente: str, ciudad: str) -> Ubicacion | None:
        mejores = sorted(((self.parecido(cliente, ciudad, u), u) for u in self.ubicaciones), key=lambda x: (-x[0], x[1].codigo))
        return mejores[0][1] if mejores and mejores[0][0] >= SUGERIR_DESDE else None

    def ubicar(self, a: ArmArma) -> None:
        """Pone en el arma su ubicación o la deja por resolver con una sugerencia."""
        a.origen, a.ubicacion_id, a.puesto_id, a.sugerida_id, a.aviso = "", None, None, None, ""
        if "ARMERILLO" in normal(a.lugar) or a.poder.strip().strip("0") == "" != a.poder.strip():
            a.estado = ARMERILLO
            return
        a.estado = POR_RESOLVER
        if not re.search(r"\d", a.poder):
            u = self.sugerir(a.cliente, a.ciudad)
            a.sugerida_id = u.id if u else None
            if not u:
                a.aviso = "El archivo no trae el PODER y el cliente no se encontró en la base comercial"
            return
        codigo = codigo_poder(a.poder)
        puesto = self.por_puesto.get(codigo)
        ubicacion = puesto.ubicacion if puesto else self.por_ubicacion.get(codigo) or self.por_ubicacion.get(codigo.split("-")[0])
        if ubicacion is None:
            u = self.sugerir(a.cliente, a.ciudad)
            a.sugerida_id = u.id if u else None
            a.aviso = f"El PODER {a.poder} no existe en la base comercial"
            return
        a.estado, a.origen, a.ubicacion_id, a.puesto_id = ASIGNADA, POR_PODER, ubicacion.id, puesto.id if puesto else None
        if palabras(a.cliente) and self.parecido(a.cliente, a.ciudad, ubicacion) < OTRO_CLIENTE:
            a.aviso = f"Se ubicó por el PODER {a.poder}, pero ese código es de {ubicacion.nombre}, que no se parece al cliente del archivo: revísela"[:300]
        elif puesto is None and codigo != canonico(ubicacion.codigo):
            a.aviso = f"El puesto {a.poder} no existe en la base comercial; se usó la ubicación {ubicacion.codigo}"
        elif puesto is not None and not puesto.activo:
            a.aviso = f"El puesto {puesto.codigo} está inactivo en la base comercial"


def puestos_para(db: Session, a: ArmArma, ubicacion_id: int) -> list[Puesto]:
    """Los puestos activos de una ubicación: primero los de código más cercano al PODER del archivo (257 30 A → 257-30) y luego
    los que más se parecen al lugar y al cliente que dice."""
    poder = codigo_poder(a.poder).split("-") if re.search(r"\d", a.poder) else []

    def cercania(codigo: str) -> int:
        """Cuántas partes del código, desde el principio, son iguales a las del PODER."""
        n = 0
        for x, y in zip(poder, canonico(codigo).split("-")):
            if x != y:
                break
            n += 1
        return n

    comunes = lambda t: {"PUERTA" if p == "PORTERIA" else "RONDA" if p == "RONDERO" else p for p in palabras(t)}  # noqa: E731
    lugar = comunes(f"{a.lugar} {a.cliente}")
    puestos = list(db.scalars(select(Puesto).where(Puesto.ubicacion_id == ubicacion_id, Puesto.activo.is_(True))))
    return sorted(puestos, key=lambda p: (-cercania(p.codigo), -sum(1 for x in lugar if any(_parecidas(x, y) for y in comunes(p.descripcion))), clave_natural(p.codigo)))


CAMPOS = ("codigo", "clase", "marca", "calibre", "tipo_permiso", "permiso", "ciudad", "poder", "cliente", "lugar")


def cargar(db: Session, filas: list[dict]) -> dict:
    """Deja el inventario igual al archivo. Las armas que ya no vienen quedan inactivas (no se borran)."""
    ubicador = Ubicador.crear(db)
    actuales = {a.serie: a for a in db.scalars(select(ArmArma))}
    vistas, nuevas, movidas = set(), 0, 0
    for f in filas:
        a = actuales.get(f["serie"])
        if a is None:
            a = ArmArma(serie=f["serie"][:40], clave="", estado=POR_RESOLVER, origen="")
            db.add(a)
            nuevas += 1
        vistas.add(f["serie"])
        antes = a.ubicacion_id
        for c in CAMPOS:
            setattr(a, c, f[c][:ArmArma.__table__.c[c].type.length])
        a.vence_permiso, a.activa = f["vence_permiso"], True
        clave = "|".join((codigo_poder(a.poder), normal(a.cliente), normal(a.lugar)))[:500]
        # Lo que confirmó una persona se respeta mientras el archivo diga lo mismo
        confirmada = a.origen == MANUAL and a.clave == clave and (a.ubicacion_id or a.estado == ARMERILLO)
        a.clave = clave
        if not confirmada:
            ubicador.ubicar(a)
        if antes and a.ubicacion_id != antes:
            movidas += 1
    retiradas = 0
    for serie, a in actuales.items():
        if serie not in vistas and a.activa:
            a.activa = False
            retiradas += 1
    db.flush()
    activas = [a for a in db.scalars(select(ArmArma).where(ArmArma.activa.is_(True)))]
    estados = Counter(a.estado for a in activas)
    return {"armas": len(activas), "nuevas": nuevas, "movidas": movidas, "retiradas": retiradas, "asignadas": estados[ASIGNADA],
            "armerillo": estados[ARMERILLO], "por_resolver": estados[POR_RESOLVER]}
