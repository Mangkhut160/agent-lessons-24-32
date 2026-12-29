"""火山引擎 HTTP 客户端：统一鉴权、超时、重试、错误映射与产物下载。"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, unquote, urlsplit

import httpx

from app.config import Settings
from app.domain.errors import DomainError
from app.models.enums import ErrorCode


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _response_digest(payload: Any, fallback_text: str = "") -> str:
    canonical = _json_dumps(payload) if payload is not None else fallback_text
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _hmac_sha256(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def _signed_headers(
    settings: Settings,
    method: str,
    url: str,
    body: bytes,
    *,
    content_type: str = "application/json",
    now: datetime | None = None,
) -> dict[str, str]:
    """兼容 Ark API Key 与火山引擎 AK/SK 两种鉴权。API Key 优先。"""

    api_key = (settings.volc_ark_api_key or "").strip()
    if api_key:
        return {"Authorization": f"Bearer {api_key}"}

    access_key = (settings.volc_access_key or "").strip()
    secret_key = (settings.volc_secret_key or "").strip()
    if not access_key or not secret_key:
        raise DomainError(
            ErrorCode.PROVIDER_ERROR,
            "火山引擎凭据不完整，需要 API Key 或 AK/SK",
        )

    parsed = urlsplit(url)
    current = now or datetime.now(timezone.utc)
    x_date = current.strftime("%Y%m%dT%H%M%SZ")
    short_date = current.strftime("%Y%m%d")
    service = settings.volc_service.strip() or "ark"
    region = settings.volc_region.strip() or "cn-beijing"
    payload_hash = hashlib.sha256(body).hexdigest()

    canonical_uri = quote(unquote(parsed.path or "/"), safe="/-_.~")
    pairs = sorted(parse_qsl(parsed.query, keep_blank_values=True))
    canonical_query = "&".join(
        f"{quote(key, safe='-_.~')}={quote(value, safe='-_.~')}"
        for key, value in pairs
    )
    canonical_headers = (
        f"content-type:{content_type.strip().lower()}\n"
        f"host:{parsed.netloc.lower()}\n"
        f"x-content-sha256:{payload_hash}\n"
        f"x-date:{x_date}\n"
    )
    signed_headers = "content-type;host;x-content-sha256;x-date"
    canonical_request = "\n".join(
        [
            method.upper(),
            canonical_uri,
            canonical_query,
            canonical_headers,
            signed_headers,
            payload_hash,
        ]
    )
    credential_scope = f"{short_date}/{region}/{service}/request"
    string_to_sign = "\n".join(
        [
            "HMAC-SHA256",
            x_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )
    # 逐层派生签名密钥，避免把 AK/SK 或中间密钥暴露在请求中。
    signing_key = _hmac_sha256(secret_key.encode("utf-8"), short_date)
    for part in (region, service, "request"):
        signing_key = hmac.new(
            signing_key, part.encode("utf-8"), hashlib.sha256
        ).digest()
    signature = hmac.new(
        signing_key, string_to_sign.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    authorization = (
        f"HMAC-SHA256 Credential={access_key}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return {
        "Authorization": authorization,
        "X-Date": x_date,
        "X-Content-Sha256": payload_hash,
    }


def _error_body(response: httpx.Response) -> dict[str, Any]:
    try:
        value = response.json()
        return value if isinstance(value, dict) else {"value": value}
    except ValueError:
        return {"text": response.text[:1000]}


def map_provider_error(response: httpx.Response) -> DomainError:
    """把提供方错误归一为项目稳定错误码，不把原始响应体直接暴露给前端。"""

    body = _error_body(response)
    error = body.get("error") if isinstance(body.get("error"), dict) else {}
    provider_code = str(
        error.get("code")
        or body.get("code")
        or body.get("error_code")
        or f"HTTP_{response.status_code}"
    )
    provider_message = str(
        error.get("message")
        or body.get("message")
        or body.get("error_message")
        or f"HTTP {response.status_code}"
    )
    lowered = f"{provider_code} {provider_message}".lower()
    moderation_markers = (
        "sensitive",
        "moderation",
        "content risk",
        "content policy",
        "审核",
        "敏感",
        "违规",
        "blocked",
    )
    quota_markers = (
        "quota",
        "insufficient",
        "balance",
        "credit",
        "billing",
        "额度",
        "余额",
    )
    if any(marker in lowered for marker in moderation_markers):
        code = ErrorCode.CONTENT_REJECTED
    elif any(marker in lowered for marker in quota_markers):
        code = ErrorCode.INSUFFICIENT_POINTS
    else:
        code = ErrorCode.PROVIDER_ERROR

    request_id = str(
        response.headers.get("x-request-id")
        or response.headers.get("x-tt-logid")
        or body.get("request_id")
        or ""
    )
    return DomainError(
        code,
        f"火山引擎调用失败：{provider_message[:240]}",
        details={
            "upstreamStatus": response.status_code,
            "upstreamCode": provider_code,
            "upstreamRequestId": request_id or None,
        },
    )


class VolcengineClient:
    """薄 HTTP 适配层，便于测试注入 MockTransport，不依赖任何官方 SDK。"""

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.AsyncClient | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.base_url = settings.volc_base_url.rstrip("/")
        self._injected_client = http_client
        self._transport = transport

    def _build_client(self) -> httpx.AsyncClient:
        if self._injected_client is not None:
            return self._injected_client
        kwargs: dict[str, Any] = {
            "timeout": httpx.Timeout(self.settings.volc_timeout_seconds),
            "follow_redirects": True,
        }
        if self._transport is not None:
            kwargs["transport"] = self._transport
        return httpx.AsyncClient(**kwargs)

    async def close(self) -> None:
        if self._injected_client is not None:
            await self._injected_client.aclose()

    async def request_json(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}/{path.lstrip('/')}"
        if params:
            url = f"{url}?{urlencode(params, doseq=True, quote_via=quote, safe='-_.~')}"
        body = (
            json.dumps(
                payload,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
            if payload is not None
            else b""
        )
        attempts = max(1, self.settings.volc_request_retries + 1)
        client = self._build_client()
        owns_client = self._injected_client is None
        try:
            for attempt in range(attempts):
                headers = {
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                    **_signed_headers(
                        self.settings,
                        method,
                        url,
                        body,
                    ),
                }
                try:
                    response = await client.request(
                        method.upper(),
                        url,
                        content=body or None,
                        headers=headers,
                    )
                except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError) as exc:
                    if attempt + 1 >= attempts:
                        raise DomainError(
                            ErrorCode.PROVIDER_ERROR,
                            "火山引擎请求超时或网络不可用",
                            details={"operation": path.lstrip("/")},
                        ) from exc
                    await asyncio.sleep(min(0.25 * (attempt + 1), 1.0))
                    continue

                if response.status_code == 429 or response.status_code >= 500:
                    if attempt + 1 < attempts:
                        await asyncio.sleep(min(0.25 * (attempt + 1), 1.0))
                        continue
                if response.status_code >= 400:
                    raise map_provider_error(response)
                if not response.content:
                    return {}
                try:
                    value = response.json()
                except ValueError as exc:
                    raise DomainError(
                        ErrorCode.PROVIDER_ERROR,
                        "火山引擎返回了无法解析的响应",
                    ) from exc
                if not isinstance(value, dict):
                    return {"data": value}
                return value
            raise DomainError(ErrorCode.PROVIDER_ERROR, "火山引擎请求未完成")
        finally:
            if owns_client:
                await client.aclose()

    async def download_bytes(self, url: str) -> tuple[bytes, str | None]:
        if url.startswith("data:"):
            try:
                header, encoded = url.split(",", 1)
                data = base64.b64decode(encoded)
                mime = header[5:].split(";", 1)[0] or None
                return data, mime
            except (ValueError, TypeError) as exc:
                raise DomainError(
                    ErrorCode.PROVIDER_ERROR, "模型返回的内联媒体数据无法解码"
                ) from exc

        client = self._build_client()
        owns_client = self._injected_client is None
        attempts = max(1, self.settings.volc_request_retries + 1)
        try:
            for attempt in range(attempts):
                try:
                    response = await client.get(url)
                except (httpx.TimeoutException, httpx.NetworkError) as exc:
                    if attempt + 1 >= attempts:
                        raise DomainError(
                            ErrorCode.PROVIDER_ERROR,
                            "火山引擎产物下载失败",
                        ) from exc
                    await asyncio.sleep(min(0.25 * (attempt + 1), 1.0))
                    continue
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt + 1 < attempts:
                        await asyncio.sleep(min(0.25 * (attempt + 1), 1.0))
                        continue
                if response.status_code >= 400:
                    raise map_provider_error(response)
                return response.content, response.headers.get("content-type")
            raise DomainError(ErrorCode.PROVIDER_ERROR, "火山引擎产物下载未完成")
        finally:
            if owns_client:
                await client.aclose()


def response_digest(payload: Any, fallback_text: str = "") -> str:
    return _response_digest(payload, fallback_text)
