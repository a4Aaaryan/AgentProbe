# syntax=docker/dockerfile:1
ARG PYTHON_IMAGE=python:3.12.12-slim-bookworm@sha256:593bd06efe90efa80dc4eee3948be7c0fde4134606dd40d8dd8dbcade98e669c

FROM ${PYTHON_IMAGE} AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /build
COPY docker/requirements-build.txt /locks/requirements-build.txt
RUN --mount=type=cache,target=/root/.cache/pip python -m pip install --require-hashes -r /locks/requirements-build.txt
COPY pyproject.toml README.md ./
COPY agentprobe/ ./agentprobe/
RUN python -m pip wheel --no-deps --no-build-isolation --wheel-dir /wheels .

FROM ${PYTHON_IMAGE} AS runtime
ARG SOURCE_REVISION=unknown
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PATH=/opt/venv/bin:$PATH AGENTPROBE_OUTPUT_DIR=/results AGENTPROBE_SOURCE_REVISION=${SOURCE_REVISION}
RUN groupadd --gid 10001 agentprobe \
    && useradd --uid 10001 --gid 10001 --create-home --no-log-init agentprobe \
    && python -m venv /opt/venv \
    && mkdir /app /results \
    && chown agentprobe:agentprobe /results
COPY docker/requirements-runtime.txt /locks/requirements-runtime.txt
RUN --mount=type=cache,target=/root/.cache/pip python -m pip install --require-hashes -r /locks/requirements-runtime.txt
RUN --mount=from=build,source=/wheels,target=/wheels python -m pip install --no-deps /wheels/agentprobe-*.whl \
    && python -m pip check
WORKDIR /app
COPY examples/retail_agent/ /app/examples/retail_agent/
USER 10001:10001
STOPSIGNAL SIGTERM
ENTRYPOINT ["/opt/venv/bin/agentprobe"]
CMD ["run", "--dataset", "/app/examples/retail_agent/smoke.json", "--agent", "reference"]

FROM runtime AS test
USER root
COPY docker/requirements-test.txt /locks/requirements-test.txt
RUN --mount=type=cache,target=/root/.cache/pip python -m pip install --require-hashes -r /locks/requirements-test.txt \
    && python -m pip check
COPY pyproject.toml /app/pyproject.toml
COPY tests/core/ /app/tests/core/
COPY docs/core/ /app/docs/core/
USER 10001:10001
ENTRYPOINT ["/opt/venv/bin/python", "-m", "pytest"]
CMD ["-q", "-p", "no:cacheprovider", "tests/core"]

FROM runtime AS distributed
USER root
COPY docker/requirements-distributed.txt /locks/requirements-distributed.txt
RUN --mount=type=cache,target=/root/.cache/pip python -m pip install --require-hashes -r /locks/requirements-distributed.txt \
    && python -m pip check
USER 10001:10001
CMD ["distributed", "worker", "--concurrency", "1"]

FROM test AS distributed-test
USER root
COPY docker/requirements-distributed.txt /locks/requirements-distributed.txt
RUN --mount=type=cache,target=/root/.cache/pip python -m pip install --require-hashes -r /locks/requirements-distributed.txt \
    && python -m pip check
USER 10001:10001
CMD ["-q", "-p", "no:cacheprovider", "tests/core/distributed"]

# The default build target stays the small native/offline image.
FROM distributed AS benchmark
COPY docker/benchmarks/ /app/benchmarks/
ENTRYPOINT ["/opt/venv/bin/python", "/app/benchmarks/run.py"]

FROM distributed AS api
USER root
COPY docker/requirements-api.txt /locks/requirements-api.txt
RUN --mount=type=cache,target=/root/.cache/pip python -m pip install --require-hashes -r /locks/requirements-api.txt \
    && python -m pip check
USER 10001:10001
ENTRYPOINT ["/opt/venv/bin/python", "-m", "agentprobe.api"]

FROM distributed-test AS api-test
USER root
COPY docker/requirements-api.txt /locks/requirements-api.txt
RUN --mount=type=cache,target=/root/.cache/pip python -m pip install --require-hashes -r /locks/requirements-api.txt \
    && python -m pip check
USER 10001:10001
CMD ["-q", "-p", "no:cacheprovider", "tests/core/api", "tests/core/test_operational.py"]

FROM runtime AS final
