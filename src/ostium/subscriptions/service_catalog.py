"""Curated domain catalog for high-traffic developer, AI and media services.

The lists are explicit so generated Clash and sing-box profiles do not depend
on external GeoIP/Geosite databases. Service domains always go through the
proxy; common Mainland-China mirrors are routed direct in the cn-direct
profile so package managers can use them without consuming proxy bandwidth.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ServiceGroup:
    key: str
    label: str
    domains: tuple[str, ...]


SERVICE_GROUPS: tuple[ServiceGroup, ...] = (
    ServiceGroup(
        "github",
        "GitHub",
        (
            "github.com",
            "githubusercontent.com",
            "githubassets.com",
            "github.io",
            "ghcr.io",
            "github.dev",
            "github.blog",
            "githubstatus.com",
            "githubapp.com",
            "githubcopilot.com",
        ),
    ),
    ServiceGroup(
        "google",
        "Google",
        (
            "google.com",
            "google.co.jp",
            "google.com.hk",
            "google.com.tw",
            "google.com.sg",
            "google.co.uk",
            "google.de",
            "googleapis.com",
            "gstatic.com",
            "googleusercontent.com",
            "googleadservices.com",
            "ggpht.com",
            "gvt1.com",
            "gvt2.com",
            "withgoogle.com",
            "g.co",
            "goo.gl",
            "gmail.com",
            "google.cn",
            "googleapis.cn",
            "gstatic.cn",
        ),
    ),
    ServiceGroup(
        "huggingface",
        "Hugging Face",
        (
            "huggingface.co",
            "huggingface.com",
            "hf.co",
        ),
    ),
    ServiceGroup(
        "youtube",
        "YouTube",
        (
            "youtube.com",
            "youtu.be",
            "ytimg.com",
            "googlevideo.com",
            "youtube-nocookie.com",
            "yt.be",
        ),
    ),
    ServiceGroup(
        "npm",
        "NPM",
        (
            "npmjs.com",
            "npmjs.org",
            "yarnpkg.com",
            "unpkg.com",
            "jsdelivr.net",
            "esm.sh",
        ),
    ),
    ServiceGroup(
        "pypi",
        "PyPI",
        (
            "pypi.org",
            "pythonhosted.org",
            "pypa.io",
        ),
    ),
    ServiceGroup(
        "dockerhub",
        "Docker Hub",
        (
            "docker.com",
            "docker.io",
            "dockerhub.com",
        ),
    ),
)

# Non-`.cn` Mainland mirrors; `.cn` mirrors are already covered by the
# DOMAIN-SUFFIX,cn,DIRECT rule in the default cn-direct profile.
DIRECT_MIRROR_DOMAINS: tuple[str, ...] = (
    "registry.npmmirror.com",
    "mirrors.aliyun.com",
    "mirrors.cloud.tencent.com",
    "mirrors.huaweicloud.com",
    "hf-mirror.com",
    "docker.m.daocloud.io",
)


def service_domains() -> list[str]:
    """Return all service domains in stable order without duplicates."""

    seen: set[str] = set()
    domains: list[str] = []
    for group in SERVICE_GROUPS:
        for domain in group.domains:
            if domain not in seen:
                seen.add(domain)
                domains.append(domain)
    return domains


__all__ = ["DIRECT_MIRROR_DOMAINS", "SERVICE_GROUPS", "ServiceGroup", "service_domains"]
