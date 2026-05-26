"""Tests for SSL configuration module."""

import os
import ssl

import pytest

from codeflow.config.ssl_config import (
    apply_tiktoken_env,
    get_aiohttp_ssl,
    get_httpx_verify,
    ssl_cert_path,
    ssl_verify_enabled,
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("CODEFLOW_SSL_VERIFY", raising=False)
    monkeypatch.delenv("CODEFLOW_SSL_CERT", raising=False)
    monkeypatch.delenv("REQUESTS_CA_BUNDLE", raising=False)
    monkeypatch.delenv("CURL_CA_BUNDLE", raising=False)
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("PYTHONHTTPSVERIFY", raising=False)


class TestSslVerifyEnabled:
    def test_default_is_true(self):
        assert ssl_verify_enabled() is True

    @pytest.mark.parametrize("val", ["false", "False", "FALSE", "0", "no", "off"])
    def test_disabled_values(self, monkeypatch, val):
        monkeypatch.setenv("CODEFLOW_SSL_VERIFY", val)
        assert ssl_verify_enabled() is False

    @pytest.mark.parametrize("val", ["true", "True", "yes", "on", "1", "anything"])
    def test_enabled_values(self, monkeypatch, val):
        monkeypatch.setenv("CODEFLOW_SSL_VERIFY", val)
        assert ssl_verify_enabled() is True


class TestSslCertPath:
    def test_default_is_none(self):
        assert ssl_cert_path() is None

    def test_empty_string_returns_none(self, monkeypatch):
        monkeypatch.setenv("CODEFLOW_SSL_CERT", "")
        assert ssl_cert_path() is None

    def test_whitespace_only_returns_none(self, monkeypatch):
        monkeypatch.setenv("CODEFLOW_SSL_CERT", "   ")
        assert ssl_cert_path() is None

    def test_returns_path_when_set(self, monkeypatch):
        monkeypatch.setenv("CODEFLOW_SSL_CERT", "/path/to/ca.pem")
        assert ssl_cert_path() == "/path/to/ca.pem"


class TestGetHttpxVerify:
    def test_default_returns_true(self):
        assert get_httpx_verify() is True

    def test_verify_false_returns_false(self, monkeypatch):
        monkeypatch.setenv("CODEFLOW_SSL_VERIFY", "false")
        assert get_httpx_verify() is False

    def test_cert_path_returns_string(self, monkeypatch):
        monkeypatch.setenv("CODEFLOW_SSL_CERT", "/path/to/ca.pem")
        assert get_httpx_verify() == "/path/to/ca.pem"

    def test_verify_false_overrides_cert(self, monkeypatch):
        monkeypatch.setenv("CODEFLOW_SSL_VERIFY", "false")
        monkeypatch.setenv("CODEFLOW_SSL_CERT", "/path/to/ca.pem")
        assert get_httpx_verify() is False


class TestGetAiohttpSsl:
    def test_default_returns_none(self):
        assert get_aiohttp_ssl() is None

    def test_verify_false_returns_false(self, monkeypatch):
        monkeypatch.setenv("CODEFLOW_SSL_VERIFY", "false")
        assert get_aiohttp_ssl() is False

    def test_cert_path_returns_ssl_context(self, monkeypatch, tmp_path):
        from subprocess import run, PIPE
        cert_file = tmp_path / "ca.pem"
        run(
            [
                "openssl", "req", "-x509", "-newkey", "rsa:2048",
                "-keyout", str(tmp_path / "key.pem"),
                "-out", str(cert_file),
                "-days", "1", "-nodes", "-subj", "/CN=test",
            ],
            check=True, stdout=PIPE, stderr=PIPE,
        )
        monkeypatch.setenv("CODEFLOW_SSL_CERT", str(cert_file))
        result = get_aiohttp_ssl()
        assert isinstance(result, ssl.SSLContext)


class TestApplyTiktokenEnv:
    def test_default_does_not_set_vars(self):
        apply_tiktoken_env()
        assert "REQUESTS_CA_BUNDLE" not in os.environ
        assert "CURL_CA_BUNDLE" not in os.environ
        assert "SSL_CERT_FILE" not in os.environ
        assert "PYTHONHTTPSVERIFY" not in os.environ

    def test_verify_false_clears_vars_and_sets_pyverify(self, monkeypatch):
        monkeypatch.setenv("REQUESTS_CA_BUNDLE", "/old/path")
        monkeypatch.setenv("CURL_CA_BUNDLE", "/old/path")
        monkeypatch.setenv("SSL_CERT_FILE", "/old/path")
        monkeypatch.setenv("CODEFLOW_SSL_VERIFY", "false")
        apply_tiktoken_env()
        assert "REQUESTS_CA_BUNDLE" not in os.environ
        assert "CURL_CA_BUNDLE" not in os.environ
        assert "SSL_CERT_FILE" not in os.environ
        assert os.environ["PYTHONHTTPSVERIFY"] == "0"

    def test_cert_sets_all_vars(self, monkeypatch):
        monkeypatch.setenv("CODEFLOW_SSL_CERT", "/path/to/ca.pem")
        apply_tiktoken_env()
        assert os.environ["REQUESTS_CA_BUNDLE"] == "/path/to/ca.pem"
        assert os.environ["CURL_CA_BUNDLE"] == "/path/to/ca.pem"
        assert os.environ["SSL_CERT_FILE"] == "/path/to/ca.pem"
