"""Compare every live table with the Django models, column by column."""

import os

from dotenv import load_dotenv

load_dotenv(r"D:\Projects\MessForecast\.env")
import psycopg  # noqa: E402

import django  # noqa: E402

import sys  # noqa: E402

sys.path.insert(0, r"D:\Projects\MessForecast")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.apps import apps as django_apps  # noqa: E402

conn = psycopg.connect(
    host=os.environ["POSTGRES_HOST"],
    port=os.environ["POSTGRES_PORT"],
    dbname=os.environ["POSTGRES_DB"],
    user=os.environ["POSTGRES_USER"],
    password=os.environ["POSTGRES_PASSWORD"],
    connect_timeout=20,
)
cur = conn.cursor()

cur.execute(
    "SELECT table_name, column_name, is_nullable, column_default "
    "FROM information_schema.columns WHERE table_schema='public' "
    "AND table_name NOT LIKE 'django_%' ORDER BY table_name, ordinal_position"
)
live = {}
for table, column, nullable, default in cur.fetchall():
    live.setdefault(table, []).append((column, nullable, default))

model_tables = {}
for model in django_apps.get_models():
    table = model._meta.db_table
    fields = {field.column for field in model._meta.local_fields}
    model_tables[table] = (model.__name__, fields)

print("Tables in the database that no model owns:")
for table in sorted(live):
    if table not in model_tables:
        print(f"  {table}")

print()
print("Columns in the database that no model declares:")
for table in sorted(live):
    if table not in model_tables:
        continue
    name, fields = model_tables[table]
    for column, nullable, default in live[table]:
        if column not in fields and column != "id":
            print(f"  {table}.{column}  nullable={nullable} default={default}")

print()
print("Columns a model declares that the database does not have:")
for table in sorted(model_tables):
    if table not in live:
        continue
    name, fields = model_tables[table]
    live_columns = {column for column, _n, _d in live[table]}
    for column in sorted(fields):
        if column not in live_columns:
            print(f"  {table}.{column}")
