"""Check and create the guardia_tic_eval database if it doesn't exist."""
import sys
import psycopg

DB_NAME = "guardia_tic_eval"
PG_USER = "postgres"
PG_HOST = "127.0.0.1"
PG_PORT = 5432


def main():
    try:
        conn = psycopg.connect(
            host=PG_HOST,
            port=PG_PORT,
            dbname="postgres",
            user=PG_USER,
            autocommit=True,
        )
    except psycopg.OperationalError as e:
        print(f"ERROR: No se pudo conectar a PostgreSQL: {e}")
        sys.exit(1)

    cur = conn.cursor()
    cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB_NAME,))
    exists = cur.fetchone()

    if exists:
        print(f"Base de datos '{DB_NAME}' ya existe.")
    else:
        cur.execute(f'CREATE DATABASE "{DB_NAME}"')
        print(f"Base de datos '{DB_NAME}' creada exitosamente.")

    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
