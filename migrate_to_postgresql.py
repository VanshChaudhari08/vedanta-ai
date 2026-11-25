import os
import sys
import django

# Set Django environment settings
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "vedanta.settings")
django.setup()

from django.db import connection, connections
from django.core.management import call_command


def test_postgres_connection():
    print("==================================================")
    print(" Vedanta.ai - PostgreSQL Migration & Setup Tool ")
    print("==================================================")
    
    db_engine = connection.settings_dict["ENGINE"]
    db_name = connection.settings_dict["NAME"]
    db_host = connection.settings_dict.get("HOST", "localhost")
    db_port = connection.settings_dict.get("PORT", "5432")

    print(f"Current Database Engine : {db_engine}")
    print(f"Database Name          : {db_name}")
    print(f"Host / Port            : {db_host}:{db_port}")

    if "postgresql" not in db_engine:
        print("\n[NOTICE] Currently running in SQLite mode.")
        print("To switch to PostgreSQL, set environment variables:")
        print("  set DB_ENGINE=postgresql")
        print("  set DB_NAME=vedanta_db")
        print("  set DB_USER=postgres")
        print("  set DB_PASSWORD=your_password")
        print("  set DB_HOST=localhost")
        print("  set DB_PORT=5432")
        print("\nRunning Django migrations on current database...")
    else:
        print("\n[SUCCESS] PostgreSQL engine detected!")
        print("Running Django migrations on PostgreSQL...")

    try:
        call_command("makemigrations", "vedanta")
        call_command("migrate")
        print("\n[SUCCESS] Database schema migrated successfully!")
    except Exception as e:
        print(f"\n[ERROR] Migration failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    test_postgres_connection()
