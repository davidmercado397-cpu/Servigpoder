"""Personal armado: nuevo desarrollo (sus tablas arm_ las crea el arranque) para Servigpoder, y el campo «Lleva arma» en los
puestos de Capacidad operativa (vacío = automático). Los administradores quedan con acceso.

Revision ID: 0071
Revises: 0070
Create Date: 2026-12-29
"""
import sqlalchemy as sa
from alembic import op

from app.core.empresas import esquemas

revision = "0071"
down_revision = "0070"
branch_labels = None
depends_on = None


def upgrade() -> None:
    con = op.get_bind()
    for esquema in esquemas(con):
        insp = sa.inspect(con)
        if insp.has_table("puesto", schema=esquema) and "lleva_arma" not in {c["name"] for c in insp.get_columns("puesto", schema=esquema)}:
            op.add_column("puesto", sa.Column("lleva_arma", sa.Boolean(), nullable=True), schema=esquema)

    empresa_id = con.execute(sa.text("select id from empresa where codigo = 'servigpoder'")).scalar()
    if empresa_id is None:
        return
    if not con.execute(sa.text("select 1 from empresa_app where empresa_id = :e and app = 'armados'"), {"e": empresa_id}).scalar():
        con.execute(sa.text("insert into empresa_app (empresa_id, app) values (:e, 'armados')"), {"e": empresa_id})
    con.execute(sa.text(
        "insert into usuario_empresa_app (usuario_id, empresa_id, app) "
        "select distinct ur.usuario_id, cast(:e as integer), 'armados' from usuario_rol ur join rol r on r.id = ur.rol_id "
        "where r.nombre = 'Administrador' and not exists (select 1 from usuario_empresa_app x "
        "where x.usuario_id = ur.usuario_id and x.empresa_id = :e and x.app = 'armados')"), {"e": empresa_id})


def downgrade() -> None:
    con = op.get_bind()
    con.execute(sa.text("delete from usuario_empresa_app where app = 'armados'"))
    con.execute(sa.text("delete from empresa_app where app = 'armados'"))
    for esquema in esquemas(con):
        if sa.inspect(con).has_table("puesto", schema=esquema):
            op.drop_column("puesto", "lleva_arma", schema=esquema)
