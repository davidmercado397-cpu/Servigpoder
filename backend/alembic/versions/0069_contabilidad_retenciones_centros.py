"""Contabilidad: retenciones revisadas de cada factura (informativo, no van en el plano) y los centros de costos de World
Office de Speed e Integrar: Administracion 4, Produccion 3, Ventas 2 (2026-12-04).

Revision ID: 0069
Revises: 0068
Create Date: 2026-12-04
"""
import sqlalchemy as sa
from alembic import op

from app.core.empresas import esquemas

revision = "0069"
down_revision = "0068"
branch_labels = None
depends_on = None

CENTROS = [("Administracion", "4"), ("Produccion", "3"), ("Ventas", "2")]


def upgrade() -> None:
    con = op.get_bind()
    for esquema in esquemas(con):
        insp = sa.inspect(con)
        if insp.has_table("ctb_factura", schema=esquema):
            con.execute(sa.text(f'ALTER TABLE "{esquema}".ctb_factura ADD COLUMN IF NOT EXISTS retenciones_detalle JSON'))
        if esquema in ("emp_speed", "emp_integrar") and insp.has_table("ctb_centro_costos", schema=esquema):
            for nombre, codigo in CENTROS:
                actualizados = con.execute(sa.text(f'update "{esquema}".ctb_centro_costos set codigo = :c, activo = true '
                                                   f'where nombre = :n'), {"n": nombre, "c": codigo}).rowcount
                if not actualizados:
                    con.execute(sa.text(f'insert into "{esquema}".ctb_centro_costos (nombre, codigo, activo) values (:n, :c, true)'),
                                {"n": nombre, "c": codigo})


def downgrade() -> None:
    con = op.get_bind()
    for esquema in esquemas(con):
        if sa.inspect(con).has_table("ctb_factura", schema=esquema):
            con.execute(sa.text(f'ALTER TABLE "{esquema}".ctb_factura DROP COLUMN IF EXISTS retenciones_detalle'))
