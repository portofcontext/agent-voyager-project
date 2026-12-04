# Local build only: fetch Google's native runtime without redistributing an image.
FROM python:3.14-slim
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy \
    AVP_ANTIGRAVITY_CLI=/opt/antigravity/antigravity AGY_CLI_DISABLE_AUTO_UPDATE=true
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN uv --no-config pip install --system \
    https://github.com/portofcontext/agent-voyager-project/releases/download/sdk-python-v0.1.0b4/agent_voyager_project-0.1.0b4-py3-none-any.whl \
    https://github.com/portofcontext/agent-voyager-project/releases/download/agent-antigravity-cli-v0.0.2/avp_antigravity_cli-0.0.2-py3-none-any.whl
RUN case "$(uname -m)" in \
      x86_64) archive=agy_cli_linux_x64.tar.gz; sha=65bbc9ed7e880eece4a7ff8a81c16fd7f469010384080708a531cf3f1fe1520e ;; \
      aarch64) archive=agy_cli_linux_arm64.tar.gz; sha=f52384af98841b81c8ed47748301688a3df011e47da67c5f0592c525a64f2a36 ;; \
      *) exit 1 ;; \
    esac \
    && curl -fsSL "https://github.com/google-antigravity/antigravity-cli/releases/download/1.5.24/$archive" -o /tmp/agy.tar.gz \
    && echo "$sha  /tmp/agy.tar.gz" | sha256sum --check - \
    && mkdir -p /opt/antigravity \
    && tar -xzf /tmp/agy.tar.gz -C /opt/antigravity \
    && rm /tmp/agy.tar.gz
WORKDIR /workspace
ENTRYPOINT ["avp-antigravity-cli"]
