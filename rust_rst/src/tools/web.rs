//! Web fetch and search tools.

use std::collections::HashMap;
use std::net::{IpAddr, ToSocketAddrs};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use anyhow::Result;
use async_trait::async_trait;
use serde_json::{Value, json};

use crate::tools::Tool;

/// Cache entry: (fetch_time, content).
type CacheStore = Arc<Mutex<HashMap<String, (Instant, String)>>>;

/// 15-minute cache TTL.
const CACHE_TTL: Duration = Duration::from_secs(15 * 60);

/// Check if a host resolves to a private / loopback IP address.
fn is_private_host(host: &str) -> bool {
    // Quick string checks for obvious private patterns.
    if host == "localhost" {
        return true;
    }
    // Try parsing as a bare IP literal.
    if let Ok(ip) = host.parse::<IpAddr>() {
        return is_private_ip(ip);
    }
    // For hostnames, try DNS resolution and check the first address.
    if let Ok(addrs) = (host, 80u16).to_socket_addrs() {
        for addr in addrs {
            if is_private_ip(addr.ip()) {
                return true;
            }
        }
    }
    false
}

fn is_private_ip(ip: IpAddr) -> bool {
    match ip {
        IpAddr::V4(v4) => {
            v4.is_loopback()
                || v4.is_private()             // 10.x, 172.16-31.x, 192.168.x
                || v4.is_link_local()          // 169.254.x
                || v4.octets()[0] == 127       // 127.x.x.x
        }
        IpAddr::V6(v6) => v6.is_loopback(),
    }
}

/// Remove expired entries from the cache.
fn purge_cache(cache: &CacheStore) {
    let Ok(mut map) = cache.lock() else {
        return;
    };
    map.retain(|_, (ts, _)| ts.elapsed() < CACHE_TTL);
}

pub struct WebFetchTool {
    client: reqwest::Client,
    cache: CacheStore,
}

impl WebFetchTool {
    pub fn new() -> Self {
        let client = reqwest::Client::builder()
            .timeout(std::time::Duration::from_secs(30))
            .user_agent(format!("codeflow-rst/{}", crate::VERSION))
            .redirect(reqwest::redirect::Policy::limited(10))
            .build()
            .unwrap_or_else(|_| reqwest::Client::new());
        Self {
            client,
            cache: Arc::new(Mutex::new(HashMap::new())),
        }
    }
}

impl Default for WebFetchTool {
    fn default() -> Self {
        Self::new()
    }
}

#[async_trait]
impl Tool for WebFetchTool {
    fn name(&self) -> &str {
        "WebFetch"
    }

    fn description(&self) -> &str {
        "Fetches content from a URL and returns it as text. HTML pages are converted to markdown."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "The URL to fetch"},
                "max_length": {"type": "integer", "description": "Maximum response length in characters"}
            },
            "required": ["url"],
            "additionalProperties": false
        })
    }

    fn read_only(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let url = args.get("url").and_then(Value::as_str).unwrap_or_default();
        if url.is_empty() {
            return Ok("Error: URL is required".to_string());
        }

        let max_length = args
            .get("max_length")
            .and_then(Value::as_u64)
            .unwrap_or(50_000) as usize;

        // Parse URL to extract host for private IP check.
        let parsed_url = match url::Url::parse(url) {
            Ok(u) => u,
            Err(e) => return Ok(format!("Error: Invalid URL: {e}")),
        };
        let host = parsed_url.host_str().unwrap_or_default();
        if is_private_host(host) {
            return Ok(format!(
                "Error: Blocked request to private/loopback host: {host}"
            ));
        }

        // Check cache.
        purge_cache(&self.cache);
        if let Ok(map) = self.cache.lock() {
            if let Some((ts, content)) = map.get(url) {
                if ts.elapsed() < CACHE_TTL {
                    return Ok(truncate_content(content, max_length));
                }
            }
        }

        let response = match self.client.get(url).send().await {
            Ok(r) => r,
            Err(e) => return Ok(format!("Error: Failed to fetch URL: {e}")),
        };

        let status = response.status();
        if !status.is_success() {
            return Ok(format!("Error: HTTP {status}"));
        }

        let content_type = response
            .headers()
            .get("content-type")
            .and_then(|v| v.to_str().ok())
            .unwrap_or("")
            .to_ascii_lowercase();

        let bytes = match response.bytes().await {
            Ok(b) => b,
            Err(e) => return Ok(format!("Error: Failed to read response body: {e}")),
        };

        let text = if content_type.contains("text/html") {
            // Convert HTML to markdown-like plain text.
            html2text::from_read(&bytes[..], 100)
        } else {
            String::from_utf8_lossy(&bytes).to_string()
        };

        // Store in cache.
        if let Ok(mut map) = self.cache.lock() {
            map.insert(url.to_string(), (Instant::now(), text.clone()));
        }

        Ok(truncate_content(&text, max_length))
    }
}

fn truncate_content(text: &str, max_length: usize) -> String {
    if text.len() > max_length {
        format!(
            "{}\n\n[Truncated at {max_length} characters]",
            &text[..max_length]
        )
    } else {
        text.to_string()
    }
}

// ---------------------------------------------------------------------------
// WebSearchTool
// ---------------------------------------------------------------------------

struct SearchResult {
    title: String,
    url: String,
    snippet: String,
}

pub struct WebSearchTool {
    client: reqwest::Client,
}

impl WebSearchTool {
    pub fn new() -> Self {
        let client = reqwest::Client::builder()
            .timeout(std::time::Duration::from_secs(30))
            .user_agent(format!("codeflow-rst/{}", crate::VERSION))
            .build()
            .unwrap_or_else(|_| reqwest::Client::new());
        Self { client }
    }

    /// Try Bing RSS as primary backend.
    async fn search_bing(&self, query: &str) -> Vec<SearchResult> {
        let search_url = format!(
            "https://www.bing.com/search?q={}&format=rss",
            urlencoding::encode(query)
        );

        let Ok(resp) = self.client.get(&search_url).send().await else {
            return Vec::new();
        };
        if !resp.status().is_success() {
            return Vec::new();
        }
        let Ok(body) = resp.text().await else {
            return Vec::new();
        };

        parse_rss_items(&body)
    }

    /// DuckDuckGo Instant Answer API as fallback.
    async fn search_duckduckgo(&self, query: &str) -> Vec<SearchResult> {
        let search_url = format!(
            "https://api.duckduckgo.com/?q={}&format=json&no_html=1&skip_disambig=1",
            urlencoding::encode(query)
        );

        let Ok(resp) = self.client.get(&search_url).send().await else {
            return Vec::new();
        };
        if !resp.status().is_success() {
            return Vec::new();
        }
        let Ok(body) = resp.text().await else {
            return Vec::new();
        };
        let Ok(json) = serde_json::from_str::<serde_json::Value>(&body) else {
            return Vec::new();
        };

        let mut results = Vec::new();

        // Instant Answer.
        if let Some(answer) = json.get("AbstractText").and_then(Value::as_str) {
            if !answer.is_empty() {
                let url = json
                    .get("AbstractURL")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_string();
                results.push(SearchResult {
                    title: "Instant Answer".to_string(),
                    url,
                    snippet: answer.to_string(),
                });
            }
        }

        // Related topics.
        if let Some(related) = json.get("RelatedTopics").and_then(Value::as_array) {
            for topic in related {
                if let Some(text) = topic.get("Text").and_then(Value::as_str) {
                    let first_url = topic
                        .get("FirstURL")
                        .and_then(Value::as_str)
                        .unwrap_or("")
                        .to_string();
                    results.push(SearchResult {
                        title: text.split('.').next().unwrap_or(text).to_string(),
                        url: first_url,
                        snippet: text.to_string(),
                    });
                }
                // Nested topics.
                if let Some(topics) = topic.get("Topics").and_then(Value::as_array) {
                    for sub in topics {
                        if let Some(text) = sub.get("Text").and_then(Value::as_str) {
                            let first_url = sub
                                .get("FirstURL")
                                .and_then(Value::as_str)
                                .unwrap_or("")
                                .to_string();
                            results.push(SearchResult {
                                title: text.split('.').next().unwrap_or(text).to_string(),
                                url: first_url,
                                snippet: text.to_string(),
                            });
                        }
                    }
                }
            }
        }

        results
    }
}

impl Default for WebSearchTool {
    fn default() -> Self {
        Self::new()
    }
}

/// Parse RSS XML to extract items using simple string search.
fn parse_rss_items(xml: &str) -> Vec<SearchResult> {
    let mut results = Vec::new();
    let mut remaining = xml;

    while let Some(item_start) = remaining.find("<item>") {
        let after_start = &remaining[item_start..];
        let Some(item_end) = after_start.find("</item>") else {
            break;
        };
        let item_block = &after_start[..item_end];

        let title = extract_tag(item_block, "title");
        let link = extract_tag(item_block, "link");
        let description = extract_tag(item_block, "description");

        if !title.is_empty() {
            results.push(SearchResult {
                title: html2text::from_read(title.as_bytes(), 80),
                url: link,
                snippet: html2text::from_read(description.as_bytes(), 200),
            });
        }

        remaining = &remaining[item_start + item_end..];
    }

    results
}

/// Extract the text content of the first occurrence of `<tag>...</tag>`.
fn extract_tag(xml: &str, tag: &str) -> String {
    let open = format!("<{tag}>");
    let close = format!("</{tag}>");
    if let Some(start) = xml.find(&open) {
        let content_start = start + open.len();
        if let Some(end) = xml[content_start..].find(&close) {
            return xml[content_start..content_start + end]
                .trim()
                .to_string();
        }
    }
    // Also handle CDATA: <tag><![CDATA[...]]></tag>
    let open_cdata = format!("<{tag}><![CDATA[");
    let close_cdata = format!("]]></{tag}>");
    if let Some(start) = xml.find(&open_cdata) {
        let content_start = start + open_cdata.len();
        if let Some(end) = xml[content_start..].find(&close_cdata) {
            return xml[content_start..content_start + end]
                .trim()
                .to_string();
        }
    }
    String::new()
}

/// Extract domain from a URL string.
fn extract_domain(url_str: &str) -> String {
    url::Url::parse(url_str)
        .ok()
        .and_then(|u| u.host_str().map(|h| h.to_string()))
        .unwrap_or_default()
}

/// Filter results by allowed/blocked domains.
fn filter_by_domains(
    results: Vec<SearchResult>,
    allowed: Option<&[String]>,
    blocked: Option<&[String]>,
) -> Vec<SearchResult> {
    results
        .into_iter()
        .filter(|r| {
            let domain = extract_domain(&r.url);
            if let Some(allowed) = allowed {
                if !allowed.is_empty() && !allowed.iter().any(|d| domain.contains(d.as_str())) {
                    return false;
                }
            }
            if let Some(blocked) = blocked {
                if blocked.iter().any(|d| domain.contains(d.as_str())) {
                    return false;
                }
            }
            true
        })
        .collect()
}

#[async_trait]
impl Tool for WebSearchTool {
    fn name(&self) -> &str {
        "WebSearch"
    }

    fn description(&self) -> &str {
        "Search the web for information using multiple search engines."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query"},
                "max_results": {"type": "integer", "description": "Maximum number of results", "default": 5},
                "allowed_domains": {"type": "array", "items": {"type": "string"}, "description": "Only include results from these domains"},
                "blocked_domains": {"type": "array", "items": {"type": "string"}, "description": "Exclude results from these domains"}
            },
            "required": ["query"],
            "additionalProperties": false
        })
    }

    fn read_only(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let query = args.get("query").and_then(Value::as_str).unwrap_or_default();
        if query.is_empty() {
            return Ok("Error: Query is required".to_string());
        }

        let max_results = args
            .get("max_results")
            .and_then(Value::as_u64)
            .unwrap_or(5) as usize;

        let allowed_domains: Option<Vec<String>> = args
            .get("allowed_domains")
            .and_then(Value::as_array)
            .map(|arr| {
                arr.iter()
                    .filter_map(|v| v.as_str().map(|s| s.to_string()))
                    .collect()
            });
        let blocked_domains: Option<Vec<String>> = args
            .get("blocked_domains")
            .and_then(Value::as_array)
            .map(|arr| {
                arr.iter()
                    .filter_map(|v| v.as_str().map(|s| s.to_string()))
                    .collect()
            });

        // Try Bing RSS first, then DuckDuckGo as fallback.
        let mut results = self.search_bing(query).await;
        if results.is_empty() {
            results = self.search_duckduckgo(query).await;
        }

        // Apply domain filtering.
        let results = filter_by_domains(
            results,
            allowed_domains.as_deref(),
            blocked_domains.as_deref(),
        );

        if results.is_empty() {
            return Ok("No results found".to_string());
        }

        let output: Vec<String> = results
            .iter()
            .take(max_results)
            .map(|r| {
                if r.url.is_empty() {
                    format!("{}: {}", r.title.trim(), r.snippet.trim())
                } else {
                    format!("[{}]({}) - {}", r.title.trim(), r.url, r.snippet.trim())
                }
            })
            .collect();

        Ok(output.join("\n"))
    }
}
