#!/bin/sh
set -eu

script_dir="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
repo_root="$(CDPATH= cd -- "${script_dir}/.." && pwd)"

registry="${ACR_REGISTRY:-crpi-yv7aerydikiw3lai.cn-beijing.personal.cr.aliyuncs.com}"
repository="${ACR_REPOSITORY:-pkulijing-dev/ha-gateway}"
ha_version="${HA_VERSION:-2026.12.3}"
image_versioned="${registry}/${repository}:${ha_version}"
image_latest="${registry}/${repository}:latest"
python_bin="${PYTHON_BIN:-${repo_root}/.venv/bin/python}"

# Fetch upstream integrations before clearing HTTP proxy env so cold caches can reach GitHub.
"${python_bin}" "${script_dir}/fetch_components.py"

# Avoid routing local builds or Aliyun ACR uploads through a local HTTP proxy.
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy

docker build \
    --platform linux/arm64 \
    --build-arg "HA_VERSION=${ha_version}" \
    -f "${script_dir}/Dockerfile" \
    -t "${image_versioned}" \
    -t "${image_latest}" \
    "${repo_root}"

verify_dir="$(mktemp -d "${TMPDIR:-/tmp}/ha-gateway-verify.XXXXXX")"
cleanup() {
    rm -rf "${verify_dir}"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# homeassistant --script check_config may exit 0 even on Invalid config errors; capture rc and output.
set +e
check_output="$(
    docker run --rm --network none \
        -v "${verify_dir}:/config" \
        -e HA_INIT_BIN=/usr/local/bin/python3 \
        "${image_versioned}" \
        -m homeassistant --script check_config --config /config 2>&1
)"
check_rc=$?
set -e
printf '%s\n' "${check_output}"
if [ "${check_rc}" -ne 0 ] || printf '%s\n' "${check_output}" | LC_ALL=C grep -Eq 'ERROR:|Invalid config'; then
    echo "error: Home Assistant check_config failed (rc=${check_rc})" >&2
    exit 1
fi

docker run --rm --network none \
    -v "${verify_dir}:/config" \
    -e HA_INIT_BIN=/bin/sh \
    "${image_versioned}" \
    -c 'ls -ld /config/custom_components/*'

docker push "${image_versioned}"
docker push "${image_latest}"
