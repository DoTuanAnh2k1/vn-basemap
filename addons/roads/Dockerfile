FROM debian:bookworm-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-psycopg2 media-types \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY server.py .
COPY www ./www
USER nobody
CMD ["python3", "-B", "server.py"]
