"""Nginx template substitution, edge limits, and Compose healthcheck."""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
NGINX_CONF = REPO_ROOT / "deploy" / "aws" / "nginx.conf"
TEMPLATE = REPO_ROOT / "deploy" / "aws" / "default.conf.template"
COMPOSE = REPO_ROOT / "deploy" / "aws" / "docker-compose.aws.yml"


def _render(domain: str = "app.example.com") -> str:
    return TEMPLATE.read_text(encoding="utf-8").replace(
        "${CLOUDFORGE_DOMAIN}", domain
    )


def test_domain_is_substituted_and_nginx_variables_are_preserved() -> None:
    rendered = _render()
    assert "app.example.com" in rendered
    assert "${CLOUDFORGE_DOMAIN}" not in rendered
    for variable in (
        "$host",
        "$remote_addr",
        "$proxy_add_x_forwarded_for",
        "$cloudforge_forwarded_proto",
        "$request_uri",
    ):
        assert variable in rendered
    main = NGINX_CONF.read_text(encoding="utf-8")
    assert "$http_upgrade" in main
    assert "$binary_remote_addr" in main
    assert "$http_x_forwarded_proto" in main
    assert "$scheme" in main


def test_zones_and_status_are_only_in_main_config() -> None:
    main = NGINX_CONF.read_text(encoding="utf-8")
    template = TEMPLATE.read_text(encoding="utf-8")
    assert "limit_req_zone" in main
    assert "limit_req_status 429;" in main
    assert "include /etc/nginx/conf.d/*.conf;" in main
    assert "limit_req_zone" not in template
    assert "limit_req_status" not in template
    for zone in (
        "pr_limit",
        "simulation_limit",
        "run_poll_limit",
        "admin_limit",
    ):
        assert zone in main
        assert f"zone={zone}" in template


def test_loopback_health_and_429_headers() -> None:
    rendered = _render()
    assert "listen 127.0.0.1:8081;" in rendered
    assert rendered.count("location = /nginx-health") == 2
    health_block = rendered.split("location = /nginx-health", 1)[1].split("}", 1)[0]
    assert "proxy_pass" not in health_block
    assert 'return 200 "ok\\n";' in health_block
    assert "return 404;" in rendered
    assert "add_header Retry-After 60 always;" in rendered
    assert "add_header Content-Type application/json always;" in rendered
    assert 'default_type "";' in rendered
    assert '"code":"rate_limited"' in rendered
    assert "error_page 429 = @rate_limited;" in rendered


def test_compose_nginx_healthcheck_and_template_mount() -> None:
    compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    nginx = compose["services"]["nginx"]
    assert "8081/nginx-health" in " ".join(nginx["healthcheck"]["test"])
    assert any(
        "default.conf.template:/etc/nginx/templates/default.conf.template" in volume
        for volume in nginx["volumes"]
    )
    assert any(
        entry.split(":", 1)[0] == "/etc/nginx/conf.d" for entry in nginx["tmpfs"]
    )
    assert nginx["environment"]["NGINX_ENVSUBST_FILTER"] == "^CLOUDFORGE_DOMAIN$"
    assert "CLOUDFORGE_DOMAIN" in nginx["environment"]
