# Task environment: {{REPO_NAME}} {{BASE_TAG}} at commit {{BASE_COMMIT}}
FROM {{BASE_IMAGE}}

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends {{APT_PACKAGES}} \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Exact upstream commit; all existing tests pass here.
RUN git init -q . \
    && git remote add origin {{REPO_URL}} \
    && git fetch -q --depth 1 origin {{BASE_COMMIT}} \
    && git checkout -q FETCH_HEAD \
    && git config --global user.email "agent@example.com" \
    && git config --global user.name "agent" \
    && git config --global --add safe.directory /app

RUN pip install --no-cache-dir --root-user-action=ignore -e . {{TEST_REQUIREMENTS}}
