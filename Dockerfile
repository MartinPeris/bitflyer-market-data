FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY src/ src/
RUN pip install --no-cache-dir . && mkdir /data && chown 10001:10001 /data
USER 10001:10001
ENTRYPOINT ["bitflyer-record"]
CMD ["--database", "/data/BTC_JPY.sqlite3"]
