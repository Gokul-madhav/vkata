"""Personal files are really gone: when an import's file and a recording's copies were deleted,
and when a person on the do-not-call list was erased.

Revision ID: 0026
Revises: 0025
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None

AT = sa.DateTime(timezone=True)


def upgrade() -> None:
    # Empty for old rows on purpose: the hourly clean-up then deletes their files too.
    op.add_column("contact_imports", sa.Column("file_deleted_at", AT))
    op.add_column("recordings", sa.Column("files_deleted_at", AT))
    op.add_column("suppression_list", sa.Column("erased_at", AT))
    # Erasing somebody who had opted out before makes their entry permanent.
    op.execute("GRANT UPDATE (reason, note, erased_at) ON suppression_list TO app_user")
    # The owner of the tables is held by row security as well (FORCE): lift it for this line.
    op.execute("ALTER TABLE suppression_list NO FORCE ROW LEVEL SECURITY")
    op.execute("UPDATE suppression_list SET erased_at = created_at WHERE reason = 'erasure'")
    op.execute("ALTER TABLE suppression_list FORCE ROW LEVEL SECURITY")
    # Picked up in silence was "other"; it is a result of its own now (values a person set stay).
    op.execute("ALTER TABLE call_analytics NO FORCE ROW LEVEL SECURITY")
    op.execute(
        "UPDATE call_analytics SET outcome = 'no_speech' WHERE source = 'rules' "
        "AND outcome = 'other' AND result -> 'outcome' ->> 'value' = 'other'"
    )
    op.execute("ALTER TABLE call_analytics FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.execute("ALTER TABLE call_analytics NO FORCE ROW LEVEL SECURITY")
    op.execute("UPDATE call_analytics SET outcome = 'other' WHERE outcome = 'no_speech'")
    op.execute("ALTER TABLE call_analytics FORCE ROW LEVEL SECURITY")
    op.execute("REVOKE UPDATE (reason, note, erased_at) ON suppression_list FROM app_user")
    op.drop_column("suppression_list", "erased_at")
    op.drop_column("recordings", "files_deleted_at")
    op.drop_column("contact_imports", "file_deleted_at")
