"""Order the meals of a day by the order they are served.

The default ordering was alphabetical, which put Dinner before Lunch on
every screen that lists a day's services. A day is worked in the order
breakfast, lunch, dinner, and it should be read in that order too.

This changes the model's ``Meta`` only. No column is touched.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("attendance", "0002_alter_attendanceaudit_batch_started_at_and_more"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="mealservice",
            options={
                "ordering": [
                    "-date",
                    models.Case(
                        models.When(meal="BREAKFAST", then=0),
                        models.When(meal="LUNCH", then=1),
                        models.When(meal="DINNER", then=2),
                        models.When(meal="SNACK", then=3),
                        default=4,
                        output_field=models.IntegerField(),
                    ),
                    "hall",
                ]
            },
        ),
    ]
