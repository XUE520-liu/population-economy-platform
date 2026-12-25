# -*- coding: utf-8 -*-
"""客户端 IP 解析 —— 仅在直连对端属于可信代理时采信转发头。

背景：服务部署在 nginx / Cloudflare / cloudflared 之后时，``request.client.host``
是代理地址；若直接取 ``X-Forwarded-For`` 的第一个地址，客户端可以伪造该头
绕过限流或污染访问日志/下载审计。

规则（``TRUSTED_PROXIES`` 默认 ``127.0.0.1,::1``，即只信任本机回环代理）：

1. 直连对端不在可信列表中 → 直接返回对端地址，忽略任何转发头；
2. 直连对端可信 → 从右向左扫描 ``X-Forwarded-For``，返回第一个「不在可信
   列表中的合法 IP」；
3. ``TRUSTED_PROXIES=*`` 表示信任全部代理，取最左地址（兼容历史行为，
   此时无法防伪造，仅用于内网隔离环境）。
"""

from __future__ import annotations

import ipaddress
from functools import lru_cache
from typing import Iterable, Optional, Union

IPNetwork = Union[ipaddress.IPv4Network, ipaddress.IPv6Network]
IPAddress = Union[ipaddress.IPv4Address, ipaddress.IPv6Address]


@lru_cache(maxsize=8)
def parse_trusted_proxies(raw: str) -> tuple[IPNetwork, ...]:
    """解析逗号分隔的 IP/CIDR 配置，非法项忽略；``*`` 不在此处理。

    Args:
        raw: 配置原文，如 ``"127.0.0.1,::1,10.0.0.0/8"``。

    Returns:
        网络对象元组（结果按原文缓存）。
    """
    networks: list[IPNetwork] = []
    for item in (raw or "").split(","):
        item = item.strip()
        if not item or item == "*":
            continue
        try:
            networks.append(ipaddress.ip_network(item, strict=False))
        except ValueError:
            continue
    return tuple(networks)


def _normalize(ip: str) -> Optional[IPAddress]:
    """解析单个 IP，去掉 IPv4-mapped IPv6 前缀；非法返回 None。"""
    try:
        addr = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        return addr.ipv4_mapped
    return addr


def _match_networks(addr: Optional[IPAddress], networks: Iterable[IPNetwork]) -> bool:
    if addr is None:
        return False
    return any(addr in net for net in networks if net.version == addr.version)


def resolve_client_ip(peer: str, forwarded_for: Optional[str], trusted_raw: str) -> str:
    """按可信代理配置计算客户端 IP（纯函数，便于测试）。

    Args:
        peer: TCP 直连对端地址（``request.client.host``）。
        forwarded_for: 原始 ``X-Forwarded-For`` 头。
        trusted_raw: ``TRUSTED_PROXIES`` 配置原文。

    Returns:
        解析出的客户端 IP 字符串。
    """
    peer_ip = (peer or "").strip() or "unknown"
    trusted_raw = (trusted_raw or "").strip()
    if not trusted_raw or not forwarded_for:
        return peer_ip

    trust_all = any(item.strip() == "*" for item in trusted_raw.split(","))
    networks = parse_trusted_proxies(trusted_raw)

    if not trust_all and not _match_networks(_normalize(peer_ip), networks):
        # 直连对端不是可信代理：忽略客户端自带的转发头
        return peer_ip

    hops = [h.strip() for h in forwarded_for.split(",") if h.strip()]
    if not hops:
        return peer_ip

    if trust_all:
        return hops[0]

    # 从右向左：最右侧的不可信地址即真实客户端（其右侧均为可信代理追加）
    for hop in reversed(hops):
        addr = _normalize(hop)
        if addr is None:
            continue
        if not _match_networks(addr, networks):
            return str(addr)
    return str(_normalize(hops[0]) or peer_ip)


def get_client_ip(request) -> str:  # noqa: ANN001 - starlette Request
    """从请求中解析客户端 IP（读取运行时 ``TRUSTED_PROXIES`` 配置）。

    Args:
        request: Starlette/FastAPI 请求对象。

    Returns:
        客户端 IP 字符串。
    """
    from app.settings import get_settings

    peer = request.client.host if getattr(request, "client", None) else "unknown"
    return resolve_client_ip(
        peer,
        request.headers.get("x-forwarded-for"),
        get_settings().trusted_proxies,
    )
