# ARCH planner (arch_plan): UI and API (FastAPI) with EvoChecker for the Pareto fronts of retries.
#
# Built and run with the adaptation app by docker-compose.yml in the ARCH folder (see README.md):
#     docker compose up --build planner
#
# apps/EvoChecker is a git submodule: run `git submodule update --init` before building.

FROM python:3.12-slim-bookworm

# Java 17: EvoChecker and the PRISM executor are compiled for Java 17
RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-17-jre-headless \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Python package, installed in editable mode so that the project root (config.json, apps/)
# is /app, as expected by arch_plan.core.uncertainty.config.PROJECT_ROOT
COPY pyproject.toml config.json ./
COPY src/ ./src/
RUN pip install --no-cache-dir -e ".[ui]"

# EvoChecker: only the jar and the PRISM libraries are used
COPY apps/EvoChecker/EvoChecker-1.1.0.jar ./apps/EvoChecker/
COPY apps/EvoChecker/libs/ ./apps/EvoChecker/libs/

# Missions and their results; mount the host data folder here to keep them
RUN mkdir -p /app/data
VOLUME ["/app/data"]

ENV PYTHONUNBUFFERED=1 \
    ARCH_PLANNER_DATA_DIR=/app/data \
    ARCH_OLLAMA_HOST=http://host.docker.internal:11434

EXPOSE 8000

CMD ["python", "-m", "arch_plan.api", "--host", "0.0.0.0", "--port", "8000", "--data-dir", "/app/data"]
