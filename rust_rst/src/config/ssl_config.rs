//! SSL/TLS configuration from environment variables.
//!
//! Environment variables:
//!     CODEFLOW_SSL_VERIFY: Set to "false" to disable SSL certificate verification.
//!     CODEFLOW_SSL_CERT: Path to a custom CA bundle file (PEM format).
//!
//! Examples:
//!     # Disable SSL verification (for corporate proxies with SSL inspection)
//!     export CODEFLOW_SSL_VERIFY=false
//!
//!     # Use custom CA bundle (for corporate proxy with custom root CA)
//!     export CODEFLOW_SSL_CERT=/path/to/corp-ca-bundle.crt

use std::env;
use std::path::PathBuf;

/// Check if SSL verification is enabled based on environment variables.
pub fn ssl_verify_enabled() -> bool {
    let val = env::var("CODEFLOW_SSL_VERIFY")
        .unwrap_or_else(|_| "true".to_string())
        .trim()
        .to_lowercase();
    !matches!(val.as_str(), "false" | "0" | "no" | "off")
}

/// Get custom CA bundle path from environment variables.
pub fn ssl_cert_path() -> Option<PathBuf> {
    env::var("CODEFLOW_SSL_CERT")
        .ok()
        .map(|cert| PathBuf::from(cert.trim()))
        .filter(|p| !p.as_os_str().is_empty())
}

/// Get SSL verification parameter for reqwest/httpx clients.
///
/// Returns:
/// - `false` if SSL verification is disabled.
/// - `Some(PathBuf)` with CA bundle path if CODEFLOW_SSL_CERT is set.
/// - `true` otherwise (default behavior).
pub fn get_reqwest_verify() -> ReqwestVerify {
    if !ssl_verify_enabled() {
        return ReqwestVerify::Disabled;
    }
    if let Some(cert) = ssl_cert_path() {
        return ReqwestVerify::CustomCa(cert);
    }
    ReqwestVerify::Default
}

/// SSL verification mode for reqwest
pub enum ReqwestVerify {
    /// Use default system certificates
    Default,
    /// Disable SSL verification
    Disabled,
    /// Use custom CA bundle
    CustomCa(PathBuf),
}

impl From<ReqwestVerify> for bool {
    fn from(value: ReqwestVerify) -> Self {
        match value {
            ReqwestVerify::Default => true,
            ReqwestVerify::Disabled => false,
            ReqwestVerify::CustomCa(_) => true,
        }
    }
}

/// Apply SSL settings for tiktoken/requests library compatibility.
///
/// When SSL verification is disabled, we set environment variables
/// to skip verification for libraries that use OpenSSL/requests internally.
pub fn apply_tiktoken_env() {
    if !ssl_verify_enabled() {
        // Remove CA bundle environment variables
        env::remove_var("REQUESTS_CA_BUNDLE");
        env::remove_var("CURL_CA_BUNDLE");
        env::remove_var("SSL_CERT_FILE");
        // Disable Python HTTPS verification
        env::set_var("PYTHONHTTPSVERIFY", "0");
    } else if let Some(cert) = ssl_cert_path() {
        // Set CA bundle for requests/tiktoken
        let cert_str = cert.to_string_lossy().to_string();
        env::set_var("REQUESTS_CA_BUNDLE", &cert_str);
        env::set_var("CURL_CA_BUNDLE", &cert_str);
        env::set_var("SSL_CERT_FILE", &cert_str);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_ssl_verify_enabled_default() {
        // Ensure env is not set
        env::remove_var("CODEFLOW_SSL_VERIFY");
        assert!(ssl_verify_enabled());
    }

    #[test]
    fn test_ssl_verify_enabled_false() {
        env::set_var("CODEFLOW_SSL_VERIFY", "false");
        assert!(!ssl_verify_enabled());
        env::remove_var("CODEFLOW_SSL_VERIFY");
    }

    #[test]
    fn test_ssl_verify_enabled_no() {
        env::set_var("CODEFLOW_SSL_VERIFY", "no");
        assert!(!ssl_verify_enabled());
        env::remove_var("CODEFLOW_SSL_VERIFY");
    }

    #[test]
    fn test_ssl_cert_path() {
        env::set_var("CODEFLOW_SSL_CERT", "/tmp/test.crt");
        let path = ssl_cert_path();
        assert_eq!(path, Some(PathBuf::from("/tmp/test.crt")));
        env::remove_var("CODEFLOW_SSL_CERT");
    }

    #[test]
    fn test_ssl_cert_path_empty() {
        env::set_var("CODEFLOW_SSL_CERT", "");
        let path = ssl_cert_path();
        assert_eq!(path, None);
        env::remove_var("CODEFLOW_SSL_CERT");
    }

    #[test]
    fn test_get_reqwest_verify_default() {
        env::remove_var("CODEFLOW_SSL_VERIFY");
        env::remove_var("CODEFLOW_SSL_CERT");
        assert!(matches!(get_reqwest_verify(), ReqwestVerify::Default));
    }

    #[test]
    fn test_get_reqwest_verify_disabled() {
        env::set_var("CODEFLOW_SSL_VERIFY", "false");
        assert!(matches!(get_reqwest_verify(), ReqwestVerify::Disabled));
        env::remove_var("CODEFLOW_SSL_VERIFY");
    }

    #[test]
    fn test_get_reqwest_verify_custom_ca() {
        env::set_var("CODEFLOW_SSL_CERT", "/tmp/ca.crt");
        assert!(matches!(get_reqwest_verify(), ReqwestVerify::CustomCa(_)));
        env::remove_var("CODEFLOW_SSL_CERT");
    }
}
