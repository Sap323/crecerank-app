"""ChatGPT ads multi-country: country belongs to impressions, ads aggregate countries.

Revision ID: 051_chatgpt_ads_countries
Revises: 050_chatgpt_ad_library
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY


revision = "051_chatgpt_ads_countries"
down_revision = "050_chatgpt_ad_library"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "chatgpt_ads",
        sa.Column(
            "countries",
            ARRAY(sa.String(length=2)),
            server_default="{}",
            nullable=True,
        ),
    )
    op.execute(
        """
        UPDATE chatgpt_ads AS ad
        SET countries = CASE
            WHEN EXISTS (
                SELECT 1
                FROM chatgpt_ad_impressions AS impression
                WHERE impression.ad_id = ad.id
            )
            THEN ARRAY(
                SELECT DISTINCT upper(impression.country)::varchar(2)
                FROM chatgpt_ad_impressions AS impression
                WHERE impression.ad_id = ad.id
                ORDER BY upper(impression.country)::varchar(2)
            )
            ELSE ARRAY[upper(ad.country)::varchar(2)]
        END
        """
    )
    op.alter_column(
        "chatgpt_ads",
        "countries",
        existing_type=ARRAY(sa.String(length=2)),
        nullable=False,
    )
    op.alter_column(
        "chatgpt_ad_impressions",
        "country",
        existing_type=sa.String(length=2),
        nullable=False,
    )
    # Mantiene también el agregado del anunciante derivado de la fuente de verdad.
    op.execute(
        """
        UPDATE chatgpt_ad_advertisers AS advertiser
        SET countries = observed.countries
        FROM (
            SELECT
                ad.advertiser_id,
                ARRAY(
                    SELECT DISTINCT upper(impression2.country)::varchar(2)
                    FROM chatgpt_ads AS ad2
                    JOIN chatgpt_ad_impressions AS impression2 ON impression2.ad_id = ad2.id
                    WHERE ad2.advertiser_id = ad.advertiser_id
                    ORDER BY upper(impression2.country)::varchar(2)
                ) AS countries
            FROM chatgpt_ads AS ad
            GROUP BY ad.advertiser_id
        ) AS observed
        WHERE observed.advertiser_id = advertiser.id
        """
    )
    op.drop_index("ix_chatgpt_ads_country", table_name="chatgpt_ads")
    op.drop_column("chatgpt_ads", "country")
    op.create_index(
        "ix_chatgpt_ads_countries",
        "chatgpt_ads",
        ["countries"],
        postgresql_using="gin",
    )
    op.create_index(
        "ix_chatgpt_ad_advertisers_countries",
        "chatgpt_ad_advertisers",
        ["countries"],
        postgresql_using="gin",
    )


def downgrade() -> None:
    op.drop_index("ix_chatgpt_ad_advertisers_countries", table_name="chatgpt_ad_advertisers")
    op.drop_index("ix_chatgpt_ads_countries", table_name="chatgpt_ads")
    op.add_column(
        "chatgpt_ads",
        sa.Column("country", sa.String(length=2), nullable=True),
    )
    op.execute(
        """
        UPDATE chatgpt_ads
        SET country = countries[1]
        """
    )
    op.alter_column(
        "chatgpt_ads",
        "country",
        existing_type=sa.String(length=2),
        nullable=False,
    )
    op.create_index("ix_chatgpt_ads_country", "chatgpt_ads", ["country"])
    op.drop_column("chatgpt_ads", "countries")
