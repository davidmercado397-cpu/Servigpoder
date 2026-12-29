"""Validación Simetric: si un arma exige el examen en toda su ubicación (como hasta ahora) o solo en su puesto exacto

Revision ID: 0073
Revises: 0072
Create Date: 2026-12-29
"""
import sqlalchemy as sa
from alembic import op

from app.core.empresas import esquemas

revision = "0073"
down_revision = "0072"
branch_labels = None
depends_on = None


def upgrade() -> None:
    con = op.get_bind()
    for esquema in esquemas(con):
        insp = sa.inspect(con)
        if insp.has_table("arm_config", schema=esquema) and "alcance" not in {c["name"] for c in insp.get_columns("arm_config", schema=esquema)}:
            op.add_column("arm_config", sa.Column("alcance", sa.String(10), nullable=False, server_default="ubicacion"), schema=esquema)


def downgrade() -> None:
    con = op.get_bind()
    for esquema in esquemas(con):
        if sa.inspect(con).has_table("arm_config", schema=esquema):
            op.drop_column("arm_config", "alcance", schema=esquema)
