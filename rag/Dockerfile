FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONUTF8=1 BUILDCONNECT_RAG_DB_PATH=/data/chroma
WORKDIR /app
COPY pyproject.toml README.md ./
COPY buildconnect_rag ./buildconnect_rag
RUN pip install --no-cache-dir .
EXPOSE 8090
CMD ["python", "-m", "buildconnect_rag.server"]
