ARG HA_VERSION=2026.12.3
FROM ghcr.io/home-assistant/home-assistant:${HA_VERSION}

# Pre-install custom integration requirements via Tsinghua mirror without upgrading HA core pins.
COPY docker/.build-cache/requirements.txt /tmp/ha-gateway-requirements.txt
RUN uv pip install --system --no-cache \
    --index-url https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple \
    -r /tmp/ha-gateway-requirements.txt \
    && rm -f /tmp/ha-gateway-requirements.txt

# Keep baked integrations and default configs outside /config so host bind mounts never shadow them.
COPY docker/.build-cache/custom_components /opt/ha-gateway/custom_components
COPY configs/ha /opt/ha-gateway/default_config
COPY docker/ha-gateway-entrypoint.sh /usr/local/bin/ha-gateway-entrypoint.sh
RUN chmod -R a+rX /opt/ha-gateway && chmod 0755 /usr/local/bin/ha-gateway-entrypoint.sh

ENTRYPOINT ["/usr/local/bin/ha-gateway-entrypoint.sh"]
