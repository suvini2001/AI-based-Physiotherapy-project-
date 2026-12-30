"""devices.token_hash: store only a hash of each device key

Existing rows keep their key in device_token until the device next logs in;
backend/sync.py find_device() then moves it to token_hash.

Safe to run on a database where the server already added the column at start-up
(backend/schema_upgrade.py adds missing columns and their indexes): it only adds
what is not there yet.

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

INDEX = 'ix_devices_token_hash'


def _inspector():
    return sa.inspect(op.get_bind())


def upgrade() -> None:
    insp = _inspector()
    if 'token_hash' not in {c['name'] for c in insp.get_columns('devices')}:
        op.add_column('devices', sa.Column('token_hash', sa.String(length=64), nullable=True))
    if INDEX not in {i['name'] for i in _inspector().get_indexes('devices')}:
        op.create_index(INDEX, 'devices', ['token_hash'], unique=True)


def downgrade() -> None:
    insp = _inspector()
    if INDEX in {i['name'] for i in insp.get_indexes('devices')}:
        op.drop_index(INDEX, table_name='devices')
    if 'token_hash' in {c['name'] for c in _inspector().get_columns('devices')}:
        op.drop_column('devices', 'token_hash')
