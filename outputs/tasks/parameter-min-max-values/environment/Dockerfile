# Task environment: click 8.5.1 at commit cf19179e8e2fd54c601378cec9e0d21bb12b6fb1
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends git less ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Exact upstream commit; all existing tests pass here.
RUN git init -q . \
    && git remote add origin https://github.com/pallets/click.git \
    && git fetch -q --depth 1 origin cf19179e8e2fd54c601378cec9e0d21bb12b6fb1 \
    && git checkout -q FETCH_HEAD \
    && git config --global user.email "agent@example.com" \
    && git config --global user.name "agent" \
    && git config --global --add safe.directory /app

RUN pip install --no-cache-dir --root-user-action=ignore -e . "pytest==9.0.2"
