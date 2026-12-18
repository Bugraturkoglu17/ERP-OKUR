"""İş emri aşamalarından "Kontrol / Test" kaldırıldı (18.12.2026 kararı).

- Tüm iş emirlerindeki (açık, tamamlanmış, iptal edilmiş) "Kontrol / Test" aşaması
  silinir; durumu daha ileriyse "Uygulama / İmalat" aşamasına geçer, notu kaybolmaz
  ("Kontrol / Test: ..." olarak Uygulama / İmalat notunun sonuna eklenir).
- "Kontrol / Test" fotoğraf kategorisi (issue) kalkar; bu kategorideki eski
  fotoğraflar "Uygulama / İmalat" (after) kategorisine taşınır.

"Tamamlandı" aşaması sıra numarası 4 olarak kalır (kod son aşamayı 4 ile tanır).
"""
from alembic import op

revision = "20261218_01"
down_revision = "20261217_04"
branch_labels = depends_on = None

_RANK = "CASE {c}.status WHEN 'completed' THEN 2 WHEN 'in_progress' THEN 1 ELSE 0 END"


def upgrade() -> None:
    r2, r3 = _RANK.format(c="s2"), _RANK.format(c="s3")
    op.execute(f"""
        UPDATE work_order_stages AS s2 SET
            status          = CASE WHEN {r3} > {r2} THEN s3.status ELSE s2.status END,
            updated_at      = CASE WHEN {r3} > {r2} THEN s3.updated_at ELSE s2.updated_at END,
            updated_by_name = CASE WHEN {r3} > {r2} THEN s3.updated_by_name ELSE s2.updated_by_name END,
            description     = CASE WHEN NULLIF(btrim(s3.description), '') IS NULL THEN s2.description
                                   ELSE concat_ws(E'\\n', NULLIF(btrim(s2.description), ''),
                                                  'Kontrol / Test: ' || btrim(s3.description)) END
        FROM work_order_stages AS s3
        WHERE s3.work_order_id = s2.work_order_id
          AND s2.stage_order = 2 AND s3.stage_order = 3
    """)
    op.execute("DELETE FROM work_order_stages WHERE stage_order = 3")
    op.execute("UPDATE work_order_photos SET photo_type = 'after' WHERE photo_type = 'issue'")


def downgrade() -> None:
    # Her iş emrine "Kontrol / Test" aşaması, Uygulama / İmalat aşamasının durumuyla geri
    # eklenir. Birleştirilen notlar ve taşınan fotoğraf kategorileri geri ayrıştırılamaz.
    op.execute("""
        INSERT INTO work_order_stages (id, work_order_id, stage_order, stage_name, status,
                                       updated_at, updated_by_name, created_at)
        SELECT gen_random_uuid(), s2.work_order_id, 3, 'Kontrol / Test', s2.status,
               s2.updated_at, s2.updated_by_name, s2.created_at
        FROM work_order_stages AS s2
        WHERE s2.stage_order = 2
          AND NOT EXISTS (SELECT 1 FROM work_order_stages x
                          WHERE x.work_order_id = s2.work_order_id AND x.stage_order = 3)
    """)
