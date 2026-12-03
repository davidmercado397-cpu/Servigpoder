"""Integrar: prefijos y consecutivos de World Office. Facturas FC / FC, la siguiente es la 2611015; cuentas de cobro FC / DS,
la siguiente es la 60; legalizaciones NC / LG, la siguiente es la 1. Si las tablas aún no existen, las siembra el arranque
con estos mismos datos.

Revision ID: 0068
Revises: 0067
Create Date: 2026-12-03
"""
import sqlalchemy as sa
from alembic import op

revision = "0068"
down_revision = "0067"
branch_labels = None
depends_on = None


def upgrade() -> None:
    con = op.get_bind()
    insp = sa.inspect(con)
    if insp.has_table("ctb_config", schema="emp_integrar"):
        con.execute(sa.text("update emp_integrar.ctb_config set tipo_documento = 'FC', prefijo = 'FC', tipo_documento_ds = 'FC', "
                            "prefijo_ds = 'DS', ultimo_fc = 2611014, ultimo_ds = 59"))
    if insp.has_table("ctb_leg_config", schema="emp_integrar"):
        con.execute(sa.text("update emp_integrar.ctb_leg_config set tipo_documento = 'NC', prefijo = 'LG', ultimo_numero = 0"))


def downgrade() -> None:
    pass
