"""The database backend for this project.

Django looks for a module called ``base`` inside the package named by
``ENGINE``. The wrapper there is PostgreSQL's, with patience when the
pooler in front of the database says no.

See ``apps/core/db/base.py`` for what the patience is for.
"""
