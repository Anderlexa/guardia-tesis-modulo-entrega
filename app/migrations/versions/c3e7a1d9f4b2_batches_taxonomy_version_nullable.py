"""batches.taxonomy_version nullable

Permite reflejar fielmente el origen: algunos results.json antiguos no traían
taxonomy_version a nivel superior (None). La columna tenía default no nulo, lo
que divergía del archivo. Se hace nullable para reconciliar verbatim.

Revision ID: c3e7a1d9f4b2
Revises: b2df61412f3f
Create Date: 2026-06-14 15:52:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c3e7a1d9f4b2'
down_revision: Union[str, Sequence[str], None] = 'b2df61412f3f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column('batches', 'taxonomy_version',
               existing_type=sa.String(length=50),
               nullable=True)


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column('batches', 'taxonomy_version',
               existing_type=sa.String(length=50),
               server_default='v2_incidentes_4clases',
               nullable=False)
