# Blood, zoxide and every shell that zoxblood sets up.
FROM debian:stable-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl clang lld git python3 python3-venv libc6-dev libicu-dev musl-dev \
    busybox dash elvish fish ksh tcsh zsh && rm -rf /var/lib/apt/lists/*
# The version of Blood comes from package.blood, by way of linux.sh.
ARG BLOOD
ARG ZOXIDE=0.11.0 NU=0.118.0 PWSH=7.7.1 XONSH=0.25.0
RUN set -e; case "$(uname -m)" in aarch64) blood=linux-arm64 rust=aarch64 ps=arm64;; *) blood=linux-x86_64 rust=x86_64 ps=x64;; esac; \
    cd /tmp; base="https://github.com/anomalyco/blood/releases/download/v$BLOOD"; \
    curl -fsSLO "$base/blood-$BLOOD-$blood.tar.gz"; curl -fsSLO "$base/SHA256SUMS.txt"; \
    grep " blood-$BLOOD-$blood.tar.gz\$" SHA256SUMS.txt | sha256sum -c -; \
    mkdir -p /opt/blood /opt/pwsh; tar -xzf "blood-$BLOOD-$blood.tar.gz" -C /opt/blood; \
    curl -fsSL "https://github.com/ajeetdsouza/zoxide/releases/download/v$ZOXIDE/zoxide-$ZOXIDE-$rust-unknown-linux-musl.tar.gz" | tar -xz -C /usr/local/bin zoxide; \
    curl -fsSL "https://github.com/nushell/nushell/releases/download/$NU/nu-$NU-$rust-unknown-linux-gnu.tar.gz" | tar -xz -C /usr/local/bin --strip-components=1 --wildcards '*/nu'; \
    curl -fsSL "https://github.com/PowerShell/PowerShell/releases/download/v$PWSH/powershell-$PWSH-linux-$ps.tar.gz" | tar -xz -C /opt/pwsh; \
    chmod +x /opt/pwsh/pwsh; ln -s /opt/pwsh/pwsh /usr/local/bin/pwsh; \
    python3 -m venv /opt/xonsh; /opt/xonsh/bin/pip install -q "xonsh==$XONSH"; ln -s /opt/xonsh/bin/xonsh /usr/local/bin/xonsh; rm -rf /tmp/*
ENV PATH="/opt/blood:$PATH" LANG=C.UTF-8
WORKDIR /work
