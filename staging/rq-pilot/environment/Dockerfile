FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl procps python3 python3-pip python3-venv \
    redis-server=5:7.0.15-1ubuntu0.24.04.6 \
    redis-tools=5:7.0.15-1ubuntu0.24.04.6 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.lock /tmp/requirements.lock
RUN python3 -m venv /opt/rq-pristine && \
    /opt/rq-pristine/bin/pip install --no-cache-dir --require-hashes --only-binary=:all: -r /tmp/requirements.lock

RUN curl -fsSL -o /tmp/rq.tar.gz \
    https://files.pythonhosted.org/packages/bb/dd/386529e533eef3d67e51a430566ebb24382e664168a6612e2260b6b12243/rq-3.0.0.tar.gz && \
    echo 'b41e39b3c36ec3faf9e2402c638a0b25fe18ebb93a1cb15193bc69694f054618  /tmp/rq.tar.gz' | sha256sum -c - && \
    mkdir -p /app && tar xzf /tmp/rq.tar.gz --strip-components=1 --exclude='*/.claude' -C /app && \
    rm /tmp/rq.tar.gz

RUN set -eu; \
    case "$(dpkg --print-architecture)" in \
      amd64) platform=linux-x64; sha256=74c5538dddbdbacc701f55ada9b49f5b28790929678fcefe7e2e0c0331e48eb2 ;; \
      arm64) platform=linux-arm64; sha256=9122e782be1afe2477fc686d38ef821670a92d5a9ae1b7a24835bf924b4d9947 ;; \
      *) exit 1 ;; \
    esac; \
    curl -fsSL -o /usr/local/bin/claude "https://downloads.claude.ai/claude-code-releases/2.1.355/${platform}/claude"; \
    echo "${sha256}  /usr/local/bin/claude" | sha256sum -c -; \
    chmod 0755 /usr/local/bin/claude

RUN useradd --create-home --shell /bin/bash agent && chown -R agent:agent /app
COPY --chmod=0755 smoke.sh /usr/local/bin/rq-smoke
COPY --chmod=0755 dev.sh /usr/local/bin/rq-dev
COPY --chown=agent:agent unique_bulk.py /app/examples/unique_bulk.py
ENV PATH="/opt/rq-pristine/bin:${PATH}"
WORKDIR /app
