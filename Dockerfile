ARG HA_VERSION=2026.12.3

FROM --platform=$BUILDPLATFORM ghcr.io/home-assistant/home-assistant:${HA_VERSION} AS component-fetcher
WORKDIR /tmp/ha-fetch
COPY docker/fetch_components.py ./fetch_components.py
RUN python3 ./fetch_components.py --output-dir /opt/ha-gateway-fetch

FROM ghcr.io/home-assistant/home-assistant:${HA_VERSION}
ARG PIP_INDEX_URL=""

COPY --from=component-fetcher /opt/ha-gateway-fetch/requirements.txt /tmp/ha-gateway-requirements.txt
RUN if [ -n "${PIP_INDEX_URL}" ]; then \
        uv pip install --system --no-cache --index-url "${PIP_INDEX_URL}" -r /tmp/ha-gateway-requirements.txt; \
    else \
        uv pip install --system --no-cache -r /tmp/ha-gateway-requirements.txt; \
    fi \
    && rm -f /tmp/ha-gateway-requirements.txt

# Keep baked integrations and Git-managed configs outside /config so host bind mounts never shadow them.
COPY --from=component-fetcher /opt/ha-gateway-fetch/custom_components /opt/ha-gateway/custom_components
COPY LICENSE /opt/ha-gateway/LICENSE
COPY configs/ha /opt/ha-gateway/default_config
COPY docker/ha-gateway-entrypoint.sh /usr/local/bin/ha-gateway-entrypoint.sh
RUN chmod -R a+rX /opt/ha-gateway && chmod 0755 /usr/local/bin/ha-gateway-entrypoint.sh

ENTRYPOINT ["/usr/local/bin/ha-gateway-entrypoint.sh"]
