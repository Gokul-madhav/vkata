-- Runs once, on the first start of an empty Postgres volume (docker-entrypoint-initdb.d).
-- Creates the separate database the test suite migrates and rolls back in.
-- Extensions are installed by Alembic migrations, not here, so RDS gets them the same way.
CREATE DATABASE vkata_test OWNER vkata;
