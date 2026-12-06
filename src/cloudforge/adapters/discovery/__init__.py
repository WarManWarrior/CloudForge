"""Static route discovery capabilities for Sprint 11C."""

from __future__ import annotations

from cloudforge.adapters.discovery.django_urls import discover_django_urls
from cloudforge.adapters.discovery.go_tree_sitter import discover_go_routes
from cloudforge.adapters.discovery.health_probe import health_probe_route
from cloudforge.adapters.discovery.nextjs_fs import discover_nextjs_routes
from cloudforge.adapters.discovery.openapi import discover_openapi_routes
from cloudforge.adapters.discovery.spring_scan import discover_spring_routes

__all__ = [
    "discover_django_urls",
    "discover_go_routes",
    "discover_nextjs_routes",
    "discover_openapi_routes",
    "discover_spring_routes",
    "health_probe_route",
]
