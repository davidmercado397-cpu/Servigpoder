"""SERA 360: turnos cuyas extras no se descuentan por el umbral semanal (se marcan E1, E2 y E3)

Revision ID: 0070
Revises: 0069
Create Date: 2026-12-11
"""
import sqlalchemy as sa
from alembic import op

from app.core.empresas import esquemas

revision = "0070"
down_revision = "0069"
branch_labels = None
depends_on = None


def upgrade() -> None:
    con = op.get_bind()
    for esquema in esquemas(con):
        insp = sa.inspect(con)
        if not insp.has_table("liq_turno", schema=esquema):
            continue
        if "extras_sin_umbral" not in {c["name"] for c in insp.get_columns("liq_turno", schema=esquema)}:
            op.add_column("liq_turno", sa.Column("extras_sin_umbral", sa.Boolean(), nullable=False, server_default=sa.false()), schema=esquema)
        con.execute(sa.text(f'''update "{esquema}".liq_turno set extras_sin_umbral = true where upper(codigo) in ('E1', 'E2', 'E3')'''))


def downgrade() -> None:
    con = op.get_bind()
    for esquema in esquemas(con):
        if sa.inspect(con).has_table("liq_turno", schema=esquema):
            op.drop_column("liq_turno", "extras_sin_umbral", schema=esquema)
