"""El desarrollo «Personal armado» se llama Validación Simetric: sus roles cambian de nombre y conservan a sus usuarios.

Revision ID: 0072
Revises: 0071
Create Date: 2026-12-29
"""
import sqlalchemy as sa
from alembic import op

revision = "0072"
down_revision = "0071"
branch_labels = None
depends_on = None

ROLES = {"Personal armado": "Validación Simetric", "Consulta personal armado": "Consulta Validación Simetric"}
DESCRIPCION = "update rol set descripcion = replace(descripcion, :a, :b) where nombre = :n"


def _renombrar(roles: dict[str, str], antes: str, ahora: str) -> None:
    con = op.get_bind()
    for viejo, nuevo in roles.items():
        con.execute(sa.text("update rol set nombre = cast(:nuevo as varchar) where nombre = :viejo "
                            "and not exists (select 1 from rol where nombre = :nuevo)"), {"nuevo": nuevo, "viejo": viejo})
        con.execute(sa.text(DESCRIPCION), {"a": antes, "b": ahora, "n": nuevo})


def upgrade() -> None:
    _renombrar(ROLES, "Personal armado:", "Validación Simetric:")


def downgrade() -> None:
    _renombrar({n: v for v, n in ROLES.items()}, "Validación Simetric:", "Personal armado:")
