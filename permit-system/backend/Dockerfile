FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONUTF8=1 UV_SYSTEM_PYTHON=1
RUN pip install --no-cache-dir uv && apt-get update && apt-get install -y --no-install-recommends fonts-noto-core fonts-noto-ui-core \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY . .
ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
CMD ["uvicorn", "src.orchestrator.app:app", "--host", "0.0.0.0", "--port", "8000"]
