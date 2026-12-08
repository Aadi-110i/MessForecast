"""Record who issued a registration code.

The deployed accounts_registrationcode table already carries the
``issued_by_id`` column. The model did not, so the office could not say
who had vouched for an account when it issued a code.

As with the user table, the column is added only if it is not already
there, so this runs on both the deployed database and a fresh one.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0005_user_academic_year_user_fee_category"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql=[
                        "ALTER TABLE accounts_registrationcode "
                        "ADD COLUMN IF NOT EXISTS issued_by_id bigint NULL",
                        """
                        DO $$
                        BEGIN
                            IF NOT EXISTS (
                                SELECT 1 FROM pg_constraint
                                WHERE conname = 'accounts_registrationcode_issued_by_id_2f6d1f97_fk_accounts_user_id'
                                  AND conrelid = 'accounts_registrationcode'::regclass
                            ) THEN
                                ALTER TABLE accounts_registrationcode
                                    ADD CONSTRAINT accounts_registrationcode_issued_by_id_2f6d1f97_fk_accounts_user_id
                                    FOREIGN KEY (issued_by_id) REFERENCES accounts_user(id)
                                    DEFERRABLE INITIALLY DEFERRED;
                            END IF;
                        END
                        $$;
                        """,
                        """
                        DO $$
                        BEGIN
                            IF NOT EXISTS (
                                SELECT 1 FROM pg_indexes
                                WHERE tablename = 'accounts_registrationcode'
                                  AND indexname = 'accounts_registrationcode_issued_by_id_2f6d1f97'
                            ) THEN
                                CREATE INDEX accounts_registrationcode_issued_by_id_2f6d1f97
                                    ON accounts_registrationcode USING btree (issued_by_id);
                            END IF;
                        END
                        $$;
                        """,
                    ],
                    reverse_sql=migrations.RunSQL.noop,
                ),
            ],
            state_operations=[
                migrations.AddField(
                    model_name="registrationcode",
                    name="issued_by",
                    field=models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=models.deletion.SET_NULL,
                        related_name="registration_codes_issued",
                        to="accounts.user",
                    ),
                ),
            ],
        ),
    ]
