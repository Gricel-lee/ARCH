# ARCH adaptation (arch_plan_adaptation): runtime adaptation API (FastAPI). It calls the planner
# through REST only, so the image has no planner, Java or EvoChecker.
#
# Built and run with the planner by docker-compose.yml in the ARCH folder (see README.md):
#     docker compose up --build adaptation

FROM python:3.12-slim-bookworm

WORKDIR /app

COPY pyproject.toml ./
COPY src/ ./src/
RUN pip install --no-cache-dir .

# Problems shared with the planner (same path in both containers) and the change log
RUN mkdir -p /app/data /app/logs
VOLUME ["/app/data", "/app/logs"]

ENV PYTHONUNBUFFERED=1 \
    ARCH_PLANNER_URL=http://planner:8000

EXPOSE 8001

CMD ["python", "-m", "arch_plan_adaptation", "--host", "0.0.0.0", "--port", "8001", "--data-dir", "/app/data"]
