FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY config ./config
COPY scripts ./scripts
COPY db ./db
COPY data/models ./data/models
COPY data/demo ./data/demo
RUN pip install --no-cache-dir -e . "psycopg[binary]>=3.2" && useradd -m -u 1000 naef && mkdir -p /app/data && chown -R naef /app
USER naef
ENV NAEF_HOME=/app/data
# Demo mode: no sign-in. Delete this line to require sign-in again.
ENV NAEF_OPEN=1
EXPOSE 7860
# Render supplies PORT; Hugging Face uses 7860
CMD ["sh", "-c", "exec naef start --public --port ${PORT:-7860}"]
