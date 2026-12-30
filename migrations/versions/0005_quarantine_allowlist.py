"""La vista de cuarentena expone solo los campos que una regla puede señalar.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-29

La 0003 quitaba nombres y email y dejaba pasar todo lo demás: una columna nueva de la fuente
(un teléfono, una dirección) llegaba tal cual a la API. Ahora es una lista de lo permitido.
Las líneas de pedido (``items``) quedan fuera: pueden llevar campos desconocidos anidados.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_MASKED_EMAIL = """
    CASE WHEN q.payload->>'email' IS NULL THEN NULL
         ELSE left(q.payload->>'email', 2) || '***'
              || coalesce(substring(q.payload->>'email' FROM '@.*$'), '')
    END
"""
_ALLOWED = """
    'customer_id', 'country', 'segment', 'signup_date', 'updated_at',
    'order_id', 'order_ts', 'status', 'currency',
    'id', 'title', 'category', 'price', 'discountPercentage', 'rating', 'stock',
    'createdAt', 'updatedAt'
"""
_ALLOWLIST = f"""
    coalesce(
        (SELECT jsonb_object_agg(f.key, f.value)
         FROM jsonb_each(q.payload) f WHERE f.key IN ({_ALLOWED})),
        '{{}}'::jsonb
    ) || CASE WHEN jsonb_exists(q.payload, 'email')
              THEN jsonb_build_object('email', {_MASKED_EMAIL})
              ELSE '{{}}'::jsonb
         END
"""
_DENYLIST_0003 = f"""
    CASE WHEN jsonb_exists(q.payload, 'email')
         THEN (q.payload - 'first_name' - 'last_name' - 'email')
              || jsonb_build_object('email', {_MASKED_EMAIL})
         ELSE q.payload - 'first_name' - 'last_name'
    END
"""


def _replace_view(payload_masked: str) -> None:
    # REPLACE conserva los permisos que fijó la 0003.
    op.execute(f"""
        CREATE OR REPLACE VIEW ops.v_quarantine AS
        SELECT q._raw_id AS quarantine_id,
               q.source_name,
               q._batch_id AS batch_id,
               r.source_ref,
               r.content_sha256,
               r.run_id,
               q._row_number AS row_number,
               q.record_key,
               q.errors,
               {payload_masked} AS payload_masked,
               q._quarantined_at AS quarantined_at
        FROM raw.quarantine q
        JOIN ops.ingestion_registry r ON r.batch_id = q._batch_id
    """)


def upgrade() -> None:
    _replace_view(_ALLOWLIST)


def downgrade() -> None:
    _replace_view(_DENYLIST_0003)
