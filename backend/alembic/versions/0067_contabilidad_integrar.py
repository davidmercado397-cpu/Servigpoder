"""Empresa Integrar con el desarrollo «Contabilidad»: sus facturas se cargan desde el Excel de la DIAN (no del correo).
Nueva columna ctb_config.fuente (correo | dian). El esquema y sus tablas los crea el arranque; la configuración de
Integrar (INTEGRAR SECURITY GROUP LTDA, NIT 901539801, fuente dian) la siembra el arranque. Los administradores quedan con
acceso.

Revision ID: 0067
Revises: 0066
Create Date: 2026-12-03
"""
import sqlalchemy as sa
from alembic import op

from app.core.empresas import esquemas

revision = "0067"
down_revision = "0066"
branch_labels = None
depends_on = None


def upgrade() -> None:
    con = op.get_bind()
    for esquema in esquemas(con):
        if sa.inspect(con).has_table("ctb_config", schema=esquema):
            con.execute(sa.text(f'ALTER TABLE "{esquema}".ctb_config ADD COLUMN IF NOT EXISTS fuente VARCHAR(10) NOT NULL DEFAULT \'correo\''))

    empresa_id = con.execute(sa.text("select id from empresa where codigo = 'integrar'")).scalar()
    if empresa_id is None:
        con.execute(sa.text('CREATE SCHEMA IF NOT EXISTS "emp_integrar"'))
        empresa_id = con.execute(sa.text(
            "insert into empresa (codigo, nombre, esquema, activa) values ('integrar', 'Integrar', 'emp_integrar', true) returning id")).scalar()
    if not con.execute(sa.text("select 1 from empresa_app where empresa_id = :e and app = 'contabilidad'"), {"e": empresa_id}).scalar():
        con.execute(sa.text("insert into empresa_app (empresa_id, app) values (:e, 'contabilidad')"), {"e": empresa_id})
    con.execute(sa.text(
        "insert into usuario_empresa_app (usuario_id, empresa_id, app) "
        "select distinct ur.usuario_id, :e, 'contabilidad' from usuario_rol ur join rol r on r.id = ur.rol_id "
        "where r.nombre = 'Administrador' and not exists (select 1 from usuario_empresa_app x "
        "where x.usuario_id = ur.usuario_id and x.empresa_id = :e and x.app = 'contabilidad')"), {"e": empresa_id})
    # Si la tabla de configuración de Integrar ya existiera (base restaurada), queda con sus datos
    if sa.inspect(con).has_table("ctb_config", schema="emp_integrar"):
        con.execute(sa.text("update emp_integrar.ctb_config set empresa_nombre = 'INTEGRAR SECURITY GROUP LTDA', "
                            "empresa_nit = '901539801', fuente = 'dian'"))


def downgrade() -> None:
    con = op.get_bind()
    empresa_id = con.execute(sa.text("select id from empresa where codigo = 'integrar'")).scalar()
    if empresa_id is not None:
        con.execute(sa.text("delete from usuario_empresa_app where empresa_id = :e and app = 'contabilidad'"), {"e": empresa_id})
        con.execute(sa.text("delete from empresa_app where empresa_id = :e and app = 'contabilidad'"), {"e": empresa_id})
