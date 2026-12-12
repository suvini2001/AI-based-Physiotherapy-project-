"""add prescription versions

Revision ID: 9c2d5e7a1b34
Revises: 7f1e4718d4d3
Create Date: 2026-12-12 12:00:00.000000

Adds prescriptions.version, prescriptions.prescribed_by and
sessions.prescription_version. Safe to run on a database that already has
the columns (the server adds them itself at start-up).
"""
import os
import sys
from typing import Sequence, Union

from alembic import op

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from prescription_versions import ensure_prescription_version_columns  # noqa: E402

revision: str = '9c2d5e7a1b34'
down_revision: Union[str, Sequence[str], None] = '7f1e4718d4d3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    ensure_prescription_version_columns(op.get_bind())


def downgrade() -> None:
    with op.batch_alter_table("sessions") as batch:
        batch.drop_column("prescription_version")
    with op.batch_alter_table("prescriptions") as batch:
        batch.drop_column("prescribed_by")
        batch.drop_column("version")
