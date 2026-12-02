# Container for running the task factory itself (docker-outside-of-docker).
#
#   docker build -t click-task-factory .
#   docker run --rm -it \
#     -v /var/run/docker.sock:/var/run/docker.sock \
#     -v "$PWD":"$PWD" -w "$PWD" \
#     -e ANTHROPIC_API_KEY \
#     click-task-factory run --n 5 --seed 7
#
# The project is mounted at the *same absolute path* as on the host so that
# paths Harbor hands to the host Docker daemon resolve correctly.
FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Docker CLI + compose/buildx plugins (the daemon is the host's, via the socket).
COPY --from=docker:27.5.1-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker:27.5.1-cli /usr/local/libexec/docker/cli-plugins /usr/local/libexec/docker/cli-plugins

COPY requirements.txt /opt/factory/requirements.txt
RUN pip install --no-cache-dir --root-user-action=ignore -r /opt/factory/requirements.txt

# Baked-in copy of the code; a project mounted at the working directory takes precedence.
COPY . /opt/factory
ENV PYTHONPATH=/opt/factory \
    PYTHONUNBUFFERED=1 \
    GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=safe.directory GIT_CONFIG_VALUE_0=*
ENTRYPOINT ["python", "-m", "factory"]
CMD ["--help"]
