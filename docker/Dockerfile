FROM python:3.14-slim

WORKDIR /app
ENV UV_NO_DEV=1

# System dependencies (Prisma engine needs libssl; curl for healthchecks)
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libssl3 \
    ca-certificates \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install uv (project dependency manager)
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /uvx /usr/local/bin/

# Install Python dependencies from the lockfile (no network at runtime)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project

# Copy application
COPY . .

# Generate the Prisma client (dummy URL; real URL is injected at runtime)
ENV PRISMA_DATABASE_URL="postgresql://flexvoice:flexvoice123@postgres:5432/flexvoice_db"
RUN uv run prisma generate

# Create non-root user
RUN useradd -m -u 1000 flexvoice && chown -R flexvoice:flexvoice /app
USER flexvoice

# prisma generate writes the client but not the native query engine binary;
# fetch it now into flexvoice's cache so the runtime image is self-contained.
RUN uv run prisma py fetch

# Health check
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD curl -fsS http://localhost:8000/health || exit 1

EXPOSE 8000

# Apply migrations, seed, then serve
CMD ["sh", "-c", "uv run prisma migrate deploy --schema prisma/schema.prisma && uv run python prisma/seed.py && uv run uvicorn app.main:app --host 0.0.0.0 --port 8000"]
