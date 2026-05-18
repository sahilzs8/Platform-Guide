#!/bin/bash
set -e

echo "Starting Zen AI Hub application..."

export ALEMBIC_CONFIG="/app/app/alembic.ini"

# Function to wait for database
wait_for_db() {
    echo "Waiting for database to be ready..."
    until uv run python -c "
import psycopg2
import os
import sys

try:
    # Use DATABASE_URL directly (same as the app will use)
    database_url = os.environ.get('DATABASE_URL')
    if not database_url:
        print('DATABASE_URL not found!')
        sys.exit(1)
    
    print(f'Trying to connect to database...')
    conn = psycopg2.connect(database_url, connect_timeout=5)
    conn.close()
    print('Database is ready!')
    sys.exit(0)
except Exception as e:
    print(f'Database not ready: {e}')
    sys.exit(1)
"; do
        echo "Database is unavailable - sleeping"
        sleep 2
    done
}

# Function to run migrations
run_migrations() {
    echo "Running database migrations..."
    uv run alembic upgrade head
    echo "Migrations completed successfully!"
}

# Wait for database to be ready
wait_for_db

if [[ "${RUN_DB_MIGRATIONS:-true}" == "true" ]]; then
    run_migrations
else
    echo "Skipping automatic migrations because RUN_DB_MIGRATIONS=${RUN_DB_MIGRATIONS}"
fi

# Execute the main command
exec "$@"
