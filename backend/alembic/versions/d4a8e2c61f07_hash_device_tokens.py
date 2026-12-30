"""devices.token_hash: store only a hash of each device key

Existing rows keep their key in device_token until the device next logs in;
backend/sync.py find_device() then moves it to token_hash.

Revision ID: d4a8e2c61f07
Revises: b1e7c0a4d2f9
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'd4a8e2c61f07'
down_revision: Union[str, Sequence[str], None] = 'b1e7c0a4d2f9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('devices', sa.Column('token_hash', sa.String(length=64), nullable=True))
    op.create_index(op.f('ix_devices_token_hash'), 'devices', ['token_hash'], unique=True)


def downgrade() -> None:
    op.drop_index(op.f('ix_devices_token_hash'), table_name='devices')
    op.drop_column('devices', 'token_hash')
