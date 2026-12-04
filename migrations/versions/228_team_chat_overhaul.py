"""Team chat overhaul: threads, reactions table, attachments, unread, presence.

Revision ID: 228_team_chat_overhaul
Revises: 227_purchase_order_project_id
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text

revision = "228_team_chat_overhaul"
down_revision = "227_purchase_order_project_id"
branch_labels = None
depends_on = None


def _has_column(inspector, table_name: str, column_name: str) -> bool:
    try:
        return column_name in {col["name"] for col in inspector.get_columns(table_name)}
    except Exception:
        return False


def _has_table(inspector, table_name: str) -> bool:
    try:
        return table_name in inspector.get_table_names()
    except Exception:
        return False


def _has_index(inspector, table_name: str, index_name: str) -> bool:
    try:
        return index_name in {ix["name"] for ix in inspector.get_indexes(table_name)}
    except Exception:
        return False


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)

    # users.last_seen_at
    if not _has_column(inspector, "users", "last_seen_at"):
        with op.batch_alter_table("users", schema=None) as batch_op:
            batch_op.add_column(sa.Column("last_seen_at", sa.DateTime(), nullable=True))

    # chat_channels new columns
    with op.batch_alter_table("chat_channels", schema=None) as batch_op:
        if not _has_column(inspector, "chat_channels", "topic"):
            batch_op.add_column(sa.Column("topic", sa.String(length=500), nullable=True))
        if not _has_column(inspector, "chat_channels", "is_default"):
            batch_op.add_column(
                sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false())
            )
        if not _has_column(inspector, "chat_channels", "auto_created_for"):
            batch_op.add_column(sa.Column("auto_created_for", sa.String(length=20), nullable=True))
        if not _has_column(inspector, "chat_channels", "direct_key"):
            batch_op.add_column(sa.Column("direct_key", sa.String(length=64), nullable=True))
        if not _has_column(inspector, "chat_channels", "last_message_at"):
            batch_op.add_column(sa.Column("last_message_at", sa.DateTime(), nullable=True))

    inspector = inspect(bind)
    if not _has_index(inspector, "chat_channels", "ix_chat_channels_direct_key"):
        with op.batch_alter_table("chat_channels", schema=None) as batch_op:
            batch_op.create_index("ix_chat_channels_direct_key", ["direct_key"], unique=True)
    if not _has_index(inspector, "chat_channels", "ix_chat_channels_last_message_at"):
        with op.batch_alter_table("chat_channels", schema=None) as batch_op:
            batch_op.create_index("ix_chat_channels_last_message_at", ["last_message_at"], unique=False)

    # chat_channel_members
    with op.batch_alter_table("chat_channel_members", schema=None) as batch_op:
        if not _has_column(inspector, "chat_channel_members", "notification_level"):
            batch_op.add_column(
                sa.Column(
                    "notification_level",
                    sa.String(length=20),
                    nullable=False,
                    server_default="all",
                )
            )
        if not _has_column(inspector, "chat_channel_members", "is_starred"):
            batch_op.add_column(
                sa.Column("is_starred", sa.Boolean(), nullable=False, server_default=sa.false())
            )
        if not _has_column(inspector, "chat_channel_members", "last_read_message_id"):
            batch_op.add_column(sa.Column("last_read_message_id", sa.Integer(), nullable=True))

    # chat_messages new columns
    with op.batch_alter_table("chat_messages", schema=None) as batch_op:
        if not _has_column(inspector, "chat_messages", "thread_root_id"):
            batch_op.add_column(sa.Column("thread_root_id", sa.Integer(), nullable=True))
        if not _has_column(inspector, "chat_messages", "reply_count"):
            batch_op.add_column(
                sa.Column("reply_count", sa.Integer(), nullable=False, server_default="0")
            )
        if not _has_column(inspector, "chat_messages", "last_reply_at"):
            batch_op.add_column(sa.Column("last_reply_at", sa.DateTime(), nullable=True))
        if not _has_column(inspector, "chat_messages", "meta"):
            batch_op.add_column(sa.Column("meta", sa.JSON(), nullable=True))
        if not _has_column(inspector, "chat_messages", "is_pinned"):
            batch_op.add_column(
                sa.Column("is_pinned", sa.Boolean(), nullable=False, server_default=sa.false())
            )
        if not _has_column(inspector, "chat_messages", "pinned_by"):
            batch_op.add_column(sa.Column("pinned_by", sa.Integer(), nullable=True))
        if not _has_column(inspector, "chat_messages", "pinned_at"):
            batch_op.add_column(sa.Column("pinned_at", sa.DateTime(), nullable=True))
        if not _has_column(inspector, "chat_messages", "deleted_at"):
            batch_op.add_column(sa.Column("deleted_at", sa.DateTime(), nullable=True))

    inspector = inspect(bind)
    if not _has_index(inspector, "chat_messages", "ix_chat_messages_thread_root_id"):
        with op.batch_alter_table("chat_messages", schema=None) as batch_op:
            batch_op.create_index("ix_chat_messages_thread_root_id", ["thread_root_id"], unique=False)
    if not _has_index(inspector, "chat_messages", "ix_chat_messages_channel_thread_id"):
        with op.batch_alter_table("chat_messages", schema=None) as batch_op:
            batch_op.create_index(
                "ix_chat_messages_channel_thread_id",
                ["channel_id", "thread_root_id", "id"],
                unique=False,
            )

    # New tables
    if not _has_table(inspector, "chat_message_reactions"):
        op.create_table(
            "chat_message_reactions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("message_id", sa.Integer(), sa.ForeignKey("chat_messages.id"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("emoji", sa.String(length=64), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("message_id", "user_id", "emoji", name="uq_chat_reaction"),
        )
        op.create_index("ix_chat_message_reactions_message_id", "chat_message_reactions", ["message_id"])
        op.create_index("ix_chat_message_reactions_user_id", "chat_message_reactions", ["user_id"])

    if not _has_table(inspector, "chat_attachments"):
        op.create_table(
            "chat_attachments",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("message_id", sa.Integer(), sa.ForeignKey("chat_messages.id"), nullable=False),
            sa.Column("storage_path", sa.String(length=500), nullable=False),
            sa.Column("filename", sa.String(length=255), nullable=False),
            sa.Column("size", sa.Integer(), nullable=True),
            sa.Column("mime_type", sa.String(length=120), nullable=True),
            sa.Column("width", sa.Integer(), nullable=True),
            sa.Column("height", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_chat_attachments_message_id", "chat_attachments", ["message_id"])

    # Backfill last_message_at from latest message
    try:
        bind.execute(
            text(
                """
                UPDATE chat_channels
                SET last_message_at = (
                    SELECT MAX(created_at) FROM chat_messages
                    WHERE chat_messages.channel_id = chat_channels.id
                      AND chat_messages.is_deleted = 0
                )
                WHERE last_message_at IS NULL
                """
            )
        )
    except Exception:
        pass

    # Backfill last_read_message_id from max read receipt per membership
    try:
        bind.execute(
            text(
                """
                UPDATE chat_channel_members
                SET last_read_message_id = (
                    SELECT MAX(r.message_id)
                    FROM chat_read_receipts r
                    JOIN chat_messages m ON m.id = r.message_id
                    WHERE r.user_id = chat_channel_members.user_id
                      AND m.channel_id = chat_channel_members.channel_id
                )
                WHERE last_read_message_id IS NULL
                """
            )
        )
    except Exception:
        pass

    # Backfill direct_key for existing DMs with exactly 2 members
    try:
        rows = bind.execute(
            text(
                """
                SELECT c.id
                FROM chat_channels c
                WHERE c.channel_type = 'direct' AND (c.direct_key IS NULL OR c.direct_key = '')
                """
            )
        ).fetchall()
        for (cid,) in rows:
            members = bind.execute(
                text("SELECT user_id FROM chat_channel_members WHERE channel_id = :cid ORDER BY user_id"),
                {"cid": cid},
            ).fetchall()
            if len(members) == 2:
                a, b = members[0][0], members[1][0]
                lo, hi = (a, b) if a < b else (b, a)
                bind.execute(
                    text("UPDATE chat_channels SET direct_key = :k WHERE id = :cid"),
                    {"k": f"{lo}:{hi}", "cid": cid},
                )
    except Exception:
        pass

    # Migrate legacy JSON reactions into chat_message_reactions
    try:
        import json

        msgs = bind.execute(
            text("SELECT id, reactions FROM chat_messages WHERE reactions IS NOT NULL")
        ).fetchall()
        for mid, reactions in msgs:
            if not reactions:
                continue
            data = reactions
            if isinstance(reactions, str):
                try:
                    data = json.loads(reactions)
                except Exception:
                    continue
            if not isinstance(data, dict):
                continue
            for emoji, user_ids in data.items():
                for uid in user_ids or []:
                    try:
                        bind.execute(
                            text(
                                """
                                INSERT INTO chat_message_reactions (message_id, user_id, emoji, created_at)
                                VALUES (:mid, :uid, :emoji, CURRENT_TIMESTAMP)
                                """
                            ),
                            {"mid": mid, "uid": int(uid), "emoji": str(emoji)[:64]},
                        )
                    except Exception:
                        pass
    except Exception:
        pass

    # Migrate legacy single attachments into chat_attachments
    try:
        rows = bind.execute(
            text(
                """
                SELECT id, attachment_url, attachment_filename, attachment_size
                FROM chat_messages
                WHERE attachment_url IS NOT NULL AND attachment_url != ''
                """
            )
        ).fetchall()
        for mid, url, filename, size in rows:
            exists = bind.execute(
                text("SELECT 1 FROM chat_attachments WHERE message_id = :mid LIMIT 1"),
                {"mid": mid},
            ).fetchone()
            if exists:
                continue
            bind.execute(
                text(
                    """
                    INSERT INTO chat_attachments (message_id, storage_path, filename, size, created_at)
                    VALUES (:mid, :path, :fname, :size, CURRENT_TIMESTAMP)
                    """
                ),
                {
                    "mid": mid,
                    "path": url,
                    "fname": filename or "attachment",
                    "size": size,
                },
            )
    except Exception:
        pass


def downgrade():
    bind = op.get_bind()
    inspector = inspect(bind)

    if _has_table(inspector, "chat_attachments"):
        op.drop_table("chat_attachments")
    if _has_table(inspector, "chat_message_reactions"):
        op.drop_table("chat_message_reactions")

    with op.batch_alter_table("chat_messages", schema=None) as batch_op:
        for col in (
            "thread_root_id",
            "reply_count",
            "last_reply_at",
            "meta",
            "is_pinned",
            "pinned_by",
            "pinned_at",
            "deleted_at",
        ):
            if _has_column(inspector, "chat_messages", col):
                batch_op.drop_column(col)

    with op.batch_alter_table("chat_channel_members", schema=None) as batch_op:
        for col in ("notification_level", "is_starred", "last_read_message_id"):
            if _has_column(inspector, "chat_channel_members", col):
                batch_op.drop_column(col)

    with op.batch_alter_table("chat_channels", schema=None) as batch_op:
        for col in ("topic", "is_default", "auto_created_for", "direct_key", "last_message_at"):
            if _has_column(inspector, "chat_channels", col):
                batch_op.drop_column(col)

    if _has_column(inspector, "users", "last_seen_at"):
        with op.batch_alter_table("users", schema=None) as batch_op:
            batch_op.drop_column("last_seen_at")
