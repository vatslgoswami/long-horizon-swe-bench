FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y \
    ca-certificates \
    curl \
    procps \
    python3 \
    python3-pip \
    python3-venv \
    && rm -rf /var/lib/apt/lists/*

RUN pip3 install --break-system-packages \
    openpyxl==3.1.5 \
    pandas==2.2.3 \
    pdfplumber==0.11.4 \
    rapidfuzz==3.10.1

RUN set -eu; \
    case "$(dpkg --print-architecture)" in \
      amd64) platform=linux-x64; sha256=74c5538dddbdbacc701f55ada9b49f5b28790929678fcefe7e2e0c0331e48eb2 ;; \
      arm64) platform=linux-arm64; sha256=9122e782be1afe2477fc686d38ef821670a92d5a9ae1b7a24835bf924b4d9947 ;; \
      *) echo "unsupported architecture" >&2; exit 1 ;; \
    esac; \
    curl -fsSL -o /usr/local/bin/claude \
      "https://downloads.claude.ai/claude-code-releases/2.1.355/${platform}/claude"; \
    echo "${sha256}  /usr/local/bin/claude" | sha256sum -c -; \
    chmod 0755 /usr/local/bin/claude

RUN useradd --create-home --shell /bin/bash agent

COPY data /tmp/task-data
RUN mkdir -p /app/data && \
    python3 /tmp/task-data/build_inputs.py && \
    rm -rf /tmp/task-data && \
    chown -R agent:agent /app

COPY --chown=agent:agent skills /home/agent/.claude/skills

WORKDIR /app
