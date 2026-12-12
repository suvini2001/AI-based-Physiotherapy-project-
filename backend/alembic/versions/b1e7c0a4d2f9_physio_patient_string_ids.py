"""physio_patient.physio_id holds the clinician string id

Revision ID: b1e7c0a4d2f9
Revises: 9c2d5e7a1b34
Create Date: 2026-12-12

The column was created as an integer foreign key to physios.id, but every
clinician id in the API is a string ("DR001"). Live-channel assignment checks
need it to be a string.
"""
from typing import Sequence, Union
import sys
from pathlib import Path

from alembic import op

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from assignments import fix_physio_id_column  # noqa: E402

revision: str = 'b1e7c0a4d2f9'
down_revision: Union[str, Sequence[str], None] = '9c2d5e7a1b34'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    fix_physio_id_column(op.get_bind())


def downgrade() -> None:
    # Ids like "DR001" cannot go back into an integer column.
    pass
