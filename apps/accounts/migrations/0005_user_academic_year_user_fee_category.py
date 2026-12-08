"""Bring the User model in line with the deployed accounts_user table.

The database this platform runs against already carries two columns on the
user table: the year of study and the mess fee category. The model did not
know about them. Because ``fee_category`` is NOT NULL with no default, that
was not a cosmetic difference: every attempt to create an account failed
with an integrity error, which meant nobody could be added to the platform
from the console.

The migration is written to be safe in both directions:

* On a database that already has the columns - which is the deployed one -
  the statements do nothing, and only Django's own record of the model
  changes.
* On a fresh database the columns are created, with the same types, the
  same nullability and the same check constraint the deployed table has.

The statements are therefore written as plain SQL with "if not exists"
guards, rather than as an ordinary AddField, which would fail on a column
that is already there.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0004_registrationcode_email"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql=[
                        "ALTER TABLE accounts_user "
                        "ADD COLUMN IF NOT EXISTS academic_year smallint NULL",
                        "ALTER TABLE accounts_user "
                        "ADD COLUMN IF NOT EXISTS fee_category varchar(32) NOT NULL DEFAULT ''",
                        # The deployed column carries no default, so the model
                        # always has to supply the value. Drop the default
                        # that ADD COLUMN needs, to leave the two alike.
                        "ALTER TABLE accounts_user ALTER COLUMN fee_category DROP DEFAULT",
                        """
                        DO $$
                        BEGIN
                            IF NOT EXISTS (
                                SELECT 1 FROM pg_constraint
                                WHERE conname = 'accounts_user_academic_year_check'
                                  AND conrelid = 'accounts_user'::regclass
                            ) THEN
                                ALTER TABLE accounts_user
                                    ADD CONSTRAINT accounts_user_academic_year_check
                                    CHECK (academic_year >= 0);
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
                    model_name="user",
                    name="academic_year",
                    field=models.PositiveSmallIntegerField(
                        blank=True,
                        help_text="The year of study, for a student. 1 to 5.",
                        null=True,
                    ),
                ),
                migrations.AddField(
                    model_name="user",
                    name="fee_category",
                    field=models.CharField(
                        blank=True,
                        default="",
                        help_text="The mess fee category, for a student.",
                        max_length=32,
                    ),
                ),
            ],
        ),
    ]
