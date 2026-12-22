ARG BUILD_FROM
FROM $BUILD_FROM

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-venv chromium fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt

COPY app /app
WORKDIR /
# Run Python directly: the base image's s6 /init would drop SUPERVISOR_TOKEN from the environment.
# config.yaml's `init: true` puts Docker's tini in front, which forwards stop signals and reaps
# Chromium's child processes.
ENTRYPOINT ["/opt/venv/bin/python3", "-m", "app.main"]
