ARG BUILD_FROM=ghcr.io/home-assistant/base:latest
ARG ALLOY_VERSION=1.3.1

FROM grafana/alloy:v${ALLOY_VERSION} AS alloy

FROM ${BUILD_FROM}

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

COPY --from=alloy /bin/alloy /usr/local/bin/alloy

RUN apk add --no-cache \
    curl \
    gcompat \
    jq \
    libc6-compat \
    python3 \
    py3-aiohttp

COPY run.sh /run.sh
COPY durable_queue.py spool.py supervisor_batch.py /usr/local/lib/alloy-logforwarder/
COPY system_log_details.py /usr/local/lib/alloy-logforwarder/system_log_details.py
COPY snippets/ /etc/alloy-logforwarder/snippets/
RUN chmod a+x /run.sh

HEALTHCHECK --interval=60s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://127.0.0.1:3101/metrics | grep -q "logqueue_worker_up 1" && alloy --version >/dev/null 2>&1 || exit 1

CMD ["/run.sh"]
