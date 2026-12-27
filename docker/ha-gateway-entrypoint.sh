#!/bin/sh
set -eu

opt_dir="${HA_GATEWAY_OPT_DIR:-/opt/ha-gateway}"
config_dir="${HA_CONFIG_DIR:-/config}"
init_bin="${HA_INIT_BIN:-/init}"

active_tmp=""
active_bak=""
active_dst=""

cleanup() {
    if [ -n "${active_tmp}" ] && [ -e "${active_tmp}" ]; then
        rm -rf "${active_tmp}"
    fi
    if [ -n "${active_bak}" ] && [ -e "${active_bak}" ] && [ -n "${active_dst}" ] && [ ! -e "${active_dst}" ]; then
        mv "${active_bak}" "${active_dst}" || true
    fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

copy_file_atomic() {
    src_file="$1"
    dst_file="$2"
    tmp_file="${dst_file}.tmp.$$"
    active_tmp="${tmp_file}"
    active_bak=""
    active_dst=""
    rm -rf "${tmp_file}"
    cp "${src_file}" "${tmp_file}"
    mv "${tmp_file}" "${dst_file}"
    active_tmp=""
}

mkdir -p "${config_dir}/custom_components"

# Sync pre-baked custom integrations when absent, or when both versions exist and differ.
# Directories lacking .ha-gateway-version are left intact to avoid rolling back HACS upgrades.
if [ -d "${opt_dir}/custom_components" ]; then
    for src_comp in "${opt_dir}/custom_components"/*; do
        [ -d "${src_comp}" ] || continue
        domain="$(basename "${src_comp}")"
        dst_comp="${config_dir}/custom_components/${domain}"
        src_ver_file="${src_comp}/.ha-gateway-version"
        dst_ver_file="${dst_comp}/.ha-gateway-version"

        need_sync=0
        if [ ! -d "${dst_comp}" ]; then
            need_sync=1
        elif [ -f "${src_ver_file}" ] && [ -f "${dst_ver_file}" ]; then
            src_ver="$(cat "${src_ver_file}")"
            dst_ver="$(cat "${dst_ver_file}")"
            if [ "${src_ver}" != "${dst_ver}" ]; then
                need_sync=1
            fi
        fi

        if [ "${need_sync}" -eq 1 ]; then
            tmp_comp="${config_dir}/custom_components/.${domain}.tmp.$$"
            bak_comp="${config_dir}/custom_components/.${domain}.bak.$$"
            active_tmp="${tmp_comp}"
            active_bak=""
            active_dst="${dst_comp}"

            rm -rf "${tmp_comp}" "${bak_comp}"
            cp -R "${src_comp}" "${tmp_comp}"
            if [ -d "${dst_comp}" ]; then
                mv "${dst_comp}" "${bak_comp}"
                active_bak="${bak_comp}"
            fi
            mv "${tmp_comp}" "${dst_comp}"
            active_tmp=""
            if [ -n "${active_bak}" ]; then
                rm -rf "${active_bak}"
                active_bak=""
            fi
            active_dst=""
        fi
    done
fi

# Seed default Home Assistant configs once (guarded by .ha-gateway-seeded) using atomic rename.
default_cfg_dir="${opt_dir}/default_config"
seed_marker="${config_dir}/.ha-gateway-seeded"
if [ -d "${default_cfg_dir}" ] && [ ! -f "${seed_marker}" ]; then
    if [ -f "${default_cfg_dir}/configuration.yaml" ] && [ ! -f "${config_dir}/configuration.yaml" ]; then
        copy_file_atomic "${default_cfg_dir}/configuration.yaml" "${config_dir}/configuration.yaml"
    fi

    if [ -f "${default_cfg_dir}/knx.yaml" ] && [ ! -f "${config_dir}/knx.yaml" ]; then
        copy_file_atomic "${default_cfg_dir}/knx.yaml" "${config_dir}/knx.yaml"
    fi

    for sub in packages prompts; do
        if [ -d "${default_cfg_dir}/${sub}" ]; then
            mkdir -p "${config_dir}/${sub}"
            for src_file in "${default_cfg_dir}/${sub}"/*; do
                [ -f "${src_file}" ] || continue
                fname="$(basename "${src_file}")"
                if [ ! -f "${config_dir}/${sub}/${fname}" ]; then
                    copy_file_atomic "${src_file}" "${config_dir}/${sub}/${fname}"
                fi
            done
        fi
    done

    tmp_marker="${seed_marker}.tmp.$$"
    active_tmp="${tmp_marker}"
    printf 'seeded\n' > "${tmp_marker}"
    mv "${tmp_marker}" "${seed_marker}"
    active_tmp=""
fi

if [ ! -x "${init_bin}" ]; then
    echo "error: HA init binary is not executable: ${init_bin}" >&2
    exit 1
fi

trap - EXIT INT TERM
exec "${init_bin}" "$@"
