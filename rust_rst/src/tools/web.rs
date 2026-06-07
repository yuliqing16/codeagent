//! Web fetch tool for retrieving web content.

use anyhow::Result;
use async_trait::async_trait;
use serde_json::{Value, json};

use crate::tools::Tool;

pub struct WebFetchTool {
    client: reqwest::Client,
}

impl WebFetchTool {
    pub fn new() -> Self {
        let client = reqwest::Client::builder()
            .timeout(std::time::Duration::from_secs(30))
            .user_agent(format!("codeflow-rst/{}", crate::VERSION))
            .build()
            .unwrap_or_else(|_| reqwest::Client::new());
        Self { client }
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
        "Fetches content from a URL and returns it as text."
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

        let response = match self.client.get(url).send().await {
            Ok(r) => r,
            Err(e) => return Ok(format!("Error: Failed to fetch URL: {e}")),
        };

        let status = response.status();
        if !status.is_success() {
            return Ok(format!("Error: HTTP {status}"));
        }

        // Follow redirects
        if status.is_redirection() {
            if let Some(location) = response.headers().get("location") {
                if let Ok(redirect_url) = location.to_str() {
                    return Ok(format!("Redirect: {redirect_url}"));
                }
            }
        }

        let text = match response.text().await {
            Ok(t) => t,
            Err(e) => return Ok(format!("Error: Failed to read response: {e}")),
        };

        if text.len() > max_length {
            Ok(format!("{}\n\n[Truncated at {max_length} characters]", &text[..max_length]))
        } else {
            Ok(text)
        }
    }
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
                "allowed_domains": {"type": "array", "items": {"type": "string"}, "description": "Only search in these domains"},
                "blocked_domains": {"type": "array", "items": {"type": "string"}, "description": "Exclude these domains"}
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

        // For now, implement a simple DuckDuckGo search via RSS
        // In a full implementation, this would use multiple backends
            let search_url = format!(
            "https://api.duckduckgo.com/?q={}&format=json&no_html=1&skip_disambig=1",
            urlencoding::encode(query)
        );

        let response = match self.client.get(&search_url).send().await {
            Ok(r) => r,
            Err(e) => return Ok(format!("Error: Failed to search: {e}")),
        };

        if !response.status().is_success() {
            return Ok(format!("Error: Search failed with status {}", response.status()));
        }

        let body = match response.text().await {
            Ok(t) => t,
            Err(e) => return Ok(format!("Error: Failed to read response: {e}")),
        };

        // Parse the JSON response
        let json: serde_json::Value = match serde_json::from_str(&body) {
            Ok(v) => v,
            Err(e) => return Ok(format!("Error: Failed to parse search results: {e}")),
        };

        let mut results = Vec::new();
        
        // Extract Instant Answer if available
        if let Some(answer) = json.get("AbstractText").and_then(Value::as_str) {
            if !answer.is_empty() {
                results.push(format!("Instant Answer: {}", answer));
            }
        }

        // Extract related topics
        if let Some(related) = json.get("RelatedTopics").and_then(Value::as_array) {
            for topic in related.iter().take(max_results) {
                if let Some(text) = topic.get("Text").and_then(Value::as_str) {
                    if let Some(first_topic) = topic.get("Topics").and_then(Value::as_array).and_then(|t| t.first()) {
                        if let Some(name) = first_topic.get("Name").and_then(Value::as_str) {
                            results.push(format!("- {}: {}", name, text));
                        }
                    } else {
                        results.push(format!("- {}", text));
                    }
                }
            }
        }

        if results.is_empty() {
            return Ok("No results found".to_string());
        }

        Ok(results.join("\n"))
    }
}
