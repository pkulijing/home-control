#!/bin/sh
set -eu

if [ "$#" -ne 1 ] || [ -z "$1" ]; then
    echo "usage: $0 <image-ref>" >&2
    exit 2
fi
image_ref="$1"

verify_vol="$(docker volume create)"
cleanup() {
    docker volume rm -f "${verify_vol}" >/dev/null 2>&1 || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# homeassistant --script check_config may exit 0 even on Invalid config errors; capture rc and output.
set +e
check_output="$(
    docker run --rm --network none \
        -v "${verify_vol}:/config" \
        -e HA_INIT_BIN=/usr/local/bin/python3 \
        "${image_ref}" \
        -m homeassistant --script check_config --config /config 2>&1
)"
check_rc=$?
set -e
printf '%s\n' "${check_output}"
# Avoid grep -q so large outputs with an early match never trigger SIGPIPE under pipefail callers.
if [ "${check_rc}" -ne 0 ] || printf '%s\n' "${check_output}" | LC_ALL=C grep -E 'ERROR:|Invalid config' >/dev/null; then
    echo "error: Home Assistant check_config failed (rc=${check_rc})" >&2
    exit 1
fi

docker run --rm --network none \
    -v "${verify_vol}:/config" \
    -e HA_INIT_BIN=/bin/sh \
    "${image_ref}" \
    -c 'set -e; for f in configuration.yaml knx.yaml automations.yaml scripts.yaml scenes.yaml packages/light_fusion.yaml packages/climate_and_covers.yaml prompts/assistant_system_prompt.txt; do test -f "/config/${f}"; done; ls -ld /config/custom_components/*'
