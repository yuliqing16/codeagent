"""SSL/TLS configuration from environment variables.

Environment variables:
    CODEFLOW_SSL_VERIFY: Set to "false" to disable SSL certificate verification.
    CODEFLOW_SSL_CERT: Path to a custom CA bundle file (PEM format).

Examples:
    # Disable SSL verification (for corporate proxies with SSL inspection)
    export CODEFLOW_SSL_VERIFY=false

    # Use custom CA bundle (for corporate proxy with custom root CA)
    export CODEFLOW_SSL_CERT=/path/to/corp-ca-bundle.crt
"""

import os
import ssl
from typing import Optional, Union


def ssl_verify_enabled() -> bool:
    """Check if SSL verification is enabled based on environment variables."""
    val = os.environ.get("CODEFLOW_SSL_VERIFY", "true").strip().lower()
    return val not in ("false", "0", "no", "off")


def ssl_cert_path() -> Optional[str]:
    """Get custom CA bundle path from environment variables."""
    cert = os.environ.get("CODEFLOW_SSL_CERT", "").strip()
    return cert if cert else None


def get_httpx_verify() -> Union[bool, str, ssl.SSLContext]:
    """Get SSL verification parameter for httpx.

    Returns:
        False if SSL verification is disabled.
        Path to CA bundle if CODEFLOW_SSL_CERT is set.
        True otherwise (default behavior).
    """
    if not ssl_verify_enabled():
        return False
    cert = ssl_cert_path()
    if cert:
        return cert
    return True


def get_aiohttp_ssl() -> Optional[Union[bool, ssl.SSLContext]]:
    """Get SSL parameter for aiohttp.

    Returns:
        False if SSL verification is disabled.
        ssl.SSLContext with custom CA bundle if CODEFLOW_SSL_CERT is set.
        None otherwise (use default behavior).
    """
    if not ssl_verify_enabled():
        return False
    cert = ssl_cert_path()
    if cert:
        return ssl.create_default_context(cafile=cert)
    return None


def apply_tiktoken_env() -> None:
    """Apply SSL settings for tiktoken/requests library.

    tiktoken uses the requests library internally, which respects:
    - REQUESTS_CA_BUNDLE: Path to custom CA bundle
    - CURL_CA_BUNDLE: Alternative CA bundle path
    - SSL_CERT_FILE: OpenSSL CA file path

    When SSL verification is disabled, we remove these env vars and
    set PYTHONHTTPSVERIFY=0 to skip verification.
    """
    if not ssl_verify_enabled():
        for key in ("REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "SSL_CERT_FILE"):
            os.environ.pop(key, None)
        os.environ["PYTHONHTTPSVERIFY"] = "0"
    else:
        cert = ssl_cert_path()
        if cert:
            os.environ["REQUESTS_CA_BUNDLE"] = cert
            os.environ["CURL_CA_BUNDLE"] = cert
            os.environ["SSL_CERT_FILE"] = cert
