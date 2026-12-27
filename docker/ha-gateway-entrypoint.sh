#!/bin/sh
set -eu

opt_dir="${HA_GATEWAY_OPT_DIR:-/opt/ha-gateway}"
config_dir="${HA_CONFIG_DIR:-/config}"
init_bin="${HA_INIT_BIN:-/init}"

active_tmp=""
active_manifest=""
active_bak=""
active_dst=""

cleanup() {
    if [ -n "${active_tmp}" ] && [ -e "${active_tmp}" ]; then
        rm -rf "${active_tmp}"
    fi
    if [ -n "${active_manifest}" ] && [ -e "${active_manifest}" ]; then
        rm -f "${active_manifest}"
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
    tmp_file="$(mktemp "${dst_file}.tmp.XXXXXX")"
    active_tmp="${tmp_file}"
    active_bak=""
    active_dst=""
    cp "${src_file}" "${tmp_file}"
    chmod 0644 "${tmp_file}"
    mv "${tmp_file}" "${dst_file}"
    active_tmp=""
}

sync_file_if_changed() {
    src_file="$1"
    dst_file="$2"
    if [ ! -f "${dst_file}" ] || ! cmp -s "${src_file}" "${dst_file}"; then
        copy_file_atomic "${src_file}" "${dst_file}"
    fi
}

seed_file_if_missing() {
    dst_file="$1"
    default_content="$2"
    if [ ! -e "${dst_file}" ]; then
        tmp_file="$(mktemp "${dst_file}.tmp.XXXXXX")"
        active_tmp="${tmp_file}"
        active_bak=""
        active_dst=""
        printf '%s\n' "${default_content}" > "${tmp_file}"
        chmod 0644 "${tmp_file}"
        mv "${tmp_file}" "${dst_file}"
        active_tmp=""
    fi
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

# Tiered /config sync:
# 1) Git-managed declarative files are refreshed on every boot when content changes,
#    and previously managed packages/prompts removed from the image are pruned via manifest.
# 2) HA runtime/UI files (.storage/, DB, user packages, automations/scripts/scenes) are never overwritten.
default_cfg_dir="${opt_dir}/default_config"
if [ -d "${default_cfg_dir}" ]; then
    for fname in configuration.yaml knx.yaml; do
        if [ -f "${default_cfg_dir}/${fname}" ]; then
            sync_file_if_changed "${default_cfg_dir}/${fname}" "${config_dir}/${fname}"
        fi
    done

    manifest_file="${config_dir}/.ha-gateway-managed-files"
    new_manifest="$(mktemp "${manifest_file}.tmp.XXXXXX")"
    active_manifest="${new_manifest}"
    : > "${new_manifest}"

    for sub in packages prompts; do
        if [ -d "${default_cfg_dir}/${sub}" ]; then
            mkdir -p "${config_dir}/${sub}"
            for src_file in "${default_cfg_dir}/${sub}"/*; do
                [ -f "${src_file}" ] || continue
                fname="$(basename "${src_file}")"
                rel_path="${sub}/${fname}"
                printf '%s\n' "${rel_path}" >> "${new_manifest}"
                sync_file_if_changed "${src_file}" "${config_dir}/${rel_path}"
            done
        fi
    done

    LC_ALL=C sort -u "${new_manifest}" -o "${new_manifest}"

    if [ -f "${manifest_file}" ]; then
        while IFS= read -r prev_rel; do
            case "${prev_rel}" in
                packages/*|prompts/*)
                    case "${prev_rel}" in
                        *..*|*/*/*) continue ;;
                    esac
                    if ! LC_ALL=C grep -Fxq -- "${prev_rel}" "${new_manifest}"; then
                        rm -f "${config_dir}/${prev_rel}"
                    fi
                    ;;
            esac
        done < "${manifest_file}"
    fi

    if [ ! -f "${manifest_file}" ] || ! cmp -s "${new_manifest}" "${manifest_file}"; then
        chmod 0644 "${new_manifest}"
        mv "${new_manifest}" "${manifest_file}"
    else
        rm -f "${new_manifest}"
    fi
    active_manifest=""
fi

seed_file_if_missing "${config_dir}/automations.yaml" "[]"
seed_file_if_missing "${config_dir}/scripts.yaml" "{}"
seed_file_if_missing "${config_dir}/scenes.yaml" "[]"

if [ ! -x "${init_bin}" ]; then
    echo "error: HA init binary is not executable: ${init_bin}" >&2
    exit 1
fi

trap - EXIT INT TERM
exec "${init_bin}" "$@"
