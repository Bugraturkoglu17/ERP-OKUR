"""İş emirlerinde eski kalmış atanan kişi adlarını kullanıcının güncel adıyla eşitler.

Kullanıcı adı değiştirildiğinde iş emrindeki kopya ad güncellenmiyordu; gecikme
bildirimleri ve listeler eski adı gösteriyordu. Yalnız veri düzeltmesidir.
"""
from alembic import op

revision = "20261215_03"
down_revision = "20261215_02"
branch_labels = depends_on = None


def upgrade():
    op.execute("""
        UPDATE work_orders w
        SET assigned_to_name = COALESCE(u.full_name, u.email)
        FROM users u
        WHERE u.id = w.assigned_to_user_id
          AND w.assigned_to_name IS DISTINCT FROM COALESCE(u.full_name, u.email)
    """)


def downgrade():
    # Eski adlar saklanmadığı için geri alınacak bir şey yok.
    pass
