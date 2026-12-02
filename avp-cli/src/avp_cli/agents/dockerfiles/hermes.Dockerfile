# Installs released packages and the pinned native Hermes runtime.
FROM python:3.14-slim
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
RUN apt-get update && apt-get install -y --no-install-recommends git ripgrep ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 --branch v0.23.6 https://github.com/NousResearch/hermes-agent.git /opt/hermes \
    && test "$(git -C /opt/hermes rev-parse HEAD)" = a6d60eda2aa6d0bf59189a79647ca8e35600a141
# Match the pinned Hermes release's dependency overrides.
RUN printf '%s\n' 'Pillow==13.0.0' 'cryptography==50.0.2' > /tmp/hermes-overrides.txt \
    && uv --no-config pip install --system --overrides /tmp/hermes-overrides.txt \
    -e '/opt/hermes[anthropic]' 'mcp>=1.28,<2' \
    https://github.com/portofcontext/agent-voyager-project/releases/download/sdk-python-v0.1.0b4/agent_voyager_project-0.1.0b4-py3-none-any.whl \
    https://github.com/portofcontext/agent-voyager-project/releases/download/agent-hermes-v0.0.1/avp_hermes-0.0.1-py3-none-any.whl
WORKDIR /workspace
ENTRYPOINT ["avp-hermes-cli"]
