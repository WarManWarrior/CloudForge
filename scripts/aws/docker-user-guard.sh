#!/usr/bin/env sh
# Block Docker container access to cloud metadata and IPv6 link-local ranges.
#
# Docker inserts its own rules into DOCKER-USER and appends a RETURN, so every
# guard rule is inserted at position 1. IPv4 metadata traffic is denied with an
# explicit 169.254.169.254/32 rule and a broader 169.254.0.0/16 rule.
#
# One exception: the API gets its AWS credentials from the metadata service, so
# its own bridge (cloudforge-api-egress in the compose file) may reach that one
# address. Builds, the runner and profiled apps are never attached to it.
#
# Usage (as root, after Docker is running):
#   ./scripts/aws/docker-user-guard.sh apply
#   ./scripts/aws/docker-user-guard.sh check
#   ./scripts/aws/docker-user-guard.sh remove
set -eu

CHAIN="DOCKER-USER"
IPV4_METADATA="169.254.169.254/32"
IPV4_LINK_LOCAL="169.254.0.0/16"
IPV6_LINK_LOCAL="fe80::/10"
API_BRIDGE="br-cf-api"

usage() {
    echo "usage: $0 {apply|check|remove}" >&2
    exit 2
}

[ "$#" -eq 1 ] || usage

require_chain() {
    if ! iptables -n -L "$CHAIN" >/dev/null 2>&1; then
        echo "iptables chain $CHAIN is unavailable; start Docker first" >&2
        exit 1
    fi
}

ipv6_available() {
    [ -e /proc/sys/net/ipv6 ]
}

require_ip6tables_if_needed() {
    if ipv6_available; then
        if ! command -v ip6tables >/dev/null 2>&1; then
            echo "/proc/sys/net/ipv6 exists but ip6tables is missing; refusing to continue" >&2
            exit 1
        fi
    else
        echo "IPv6 is disabled in the kernel; skipping ip6tables rules" >&2
    fi
}

apply_rule() {
    table="$1"
    rule="$2"
    if ! "$table" -C DOCKER-USER -d "$rule" -j DROP >/dev/null 2>&1; then
        "$table" -I DOCKER-USER 1 -d "$rule" -j DROP
    fi
}

check_rule() {
    table="$1"
    rule="$2"
    if ! "$table" -C DOCKER-USER -d "$rule" -j DROP >/dev/null 2>&1; then
        echo "missing $table rule in DOCKER-USER: -d $rule -j DROP" >&2
        exit 1
    fi
}

remove_rule() {
    table="$1"
    rule="$2"
    while "$table" -C DOCKER-USER -d "$rule" -j DROP >/dev/null 2>&1; do
        "$table" -D DOCKER-USER -d "$rule" -j DROP
    done
}

remove_api_exception() {
    while iptables -C DOCKER-USER -i "$API_BRIDGE" -d "$IPV4_METADATA" -j RETURN >/dev/null 2>&1; do
        iptables -D DOCKER-USER -i "$API_BRIDGE" -d "$IPV4_METADATA" -j RETURN
    done
}

apply_all() {
    require_chain
    apply_rule iptables "$IPV4_METADATA"
    apply_rule iptables "$IPV4_LINK_LOCAL"
    # Re-inserted every time so it always sits above the DROP rules.
    remove_api_exception
    iptables -I DOCKER-USER 1 -i "$API_BRIDGE" -d "$IPV4_METADATA" -j RETURN
    require_ip6tables_if_needed
    if ipv6_available; then
        apply_rule ip6tables "$IPV6_LINK_LOCAL"
    fi
    if command -v netfilter-persistent >/dev/null 2>&1; then
        netfilter-persistent save >/dev/null 2>&1 || true
    fi
    echo "DOCKER-USER metadata/link-local guard applied"
}

check_all() {
    require_chain
    check_rule iptables "$IPV4_METADATA"
    check_rule iptables "$IPV4_LINK_LOCAL"
    require_ip6tables_if_needed
    if ipv6_available; then
        check_rule ip6tables "$IPV6_LINK_LOCAL"
    fi
    echo "DOCKER-USER metadata/link-local guard present"
}

remove_all() {
    require_chain
    remove_api_exception
    remove_rule iptables "$IPV4_METADATA"
    remove_rule iptables "$IPV4_LINK_LOCAL"
    if ipv6_available && command -v ip6tables >/dev/null 2>&1; then
        remove_rule ip6tables "$IPV6_LINK_LOCAL"
    fi
    echo "DOCKER-USER metadata/link-local guard removed"
}

case "$1" in
    apply) apply_all ;;
    check) check_all ;;
    remove) remove_all ;;
    *) usage ;;
esac
