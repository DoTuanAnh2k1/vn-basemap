FROM python:3.12-slim-bookworm
RUN pip install --no-cache-dir mcp==2.4.1
WORKDIR /app
COPY server.py services.py ./
USER nobody
ENTRYPOINT ["python", "server.py"]
