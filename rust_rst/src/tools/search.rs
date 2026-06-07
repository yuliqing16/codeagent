use std::fs;
use std::path::{Path, PathBuf};

use anyhow::Result;
use async_trait::async_trait;
use glob::glob;
use regex::RegexBuilder;
use serde_json::{Value, json};

use crate::tools::Tool;

pub struct GlobTool {
    workspace_root: PathBuf,
}

impl GlobTool {
    pub fn new(workspace_root: impl Into<PathBuf>) -> Self {
        Self {
            workspace_root: workspace_root.into(),
        }
    }

    fn resolve_search_path(&self, path: Option<&str>) -> PathBuf {
        let raw = path
            .map(PathBuf::from)
            .unwrap_or_else(|| self.workspace_root.clone());
        if raw.is_absolute() {
            raw
        } else {
            self.workspace_root.join(raw)
        }
    }
}

#[async_trait]
impl Tool for GlobTool {
    fn name(&self) -> &str {
        "Glob"
    }

    fn description(&self) -> &str {
        "Fast file pattern matching tool that supports glob patterns like **/*.py."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "The glob pattern to match files against"},
                "path": {"type": "string", "description": "The directory to search in"}
            },
            "required": ["pattern"],
            "additionalProperties": false
        })
    }

    fn read_only(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let pattern = args.get("pattern").and_then(Value::as_str).unwrap_or_default();
        let search_path = self.resolve_search_path(args.get("path").and_then(Value::as_str));
        let full_pattern = search_path.join(pattern);
        let mut matches = Vec::new();
        for entry in glob(&full_pattern.to_string_lossy())? {
            let path = entry?;
            let mtime = path
                .metadata()
                .and_then(|metadata| metadata.modified())
                .ok();
            matches.push((path, mtime));
        }
        matches.sort_by(|left, right| right.1.cmp(&left.1));
        matches.dedup_by(|left, right| left.0 == right.0);
        if matches.is_empty() {
            Ok(format!("No files found matching pattern: {pattern}"))
        } else {
            Ok(matches
                .into_iter()
                .map(|(path, _)| path.to_string_lossy().to_string())
                .collect::<Vec<_>>()
                .join("\n"))
        }
    }
}

pub struct GrepTool {
    workspace_root: PathBuf,
}

impl GrepTool {
    pub fn new(workspace_root: impl Into<PathBuf>) -> Self {
        Self {
            workspace_root: workspace_root.into(),
        }
    }

    fn resolve_search_path(&self, path: Option<&str>) -> PathBuf {
        let raw = path
            .map(PathBuf::from)
            .unwrap_or_else(|| self.workspace_root.clone());
        if raw.is_absolute() {
            raw
        } else {
            self.workspace_root.join(raw)
        }
    }

    fn iter_files(&self, search_path: &Path, glob_pattern: Option<&str>) -> Vec<PathBuf> {
        if search_path.is_file() {
            return vec![search_path.to_path_buf()];
        }
        if let Some(glob_pattern) = glob_pattern {
            let full_pattern = search_path.join(glob_pattern);
            return glob(&full_pattern.to_string_lossy())
                .into_iter()
                .flatten()
                .filter_map(Result::ok)
                .filter(|path| path.is_file())
                .collect();
        }

        let mut result = Vec::new();
        let mut stack = vec![search_path.to_path_buf()];
        while let Some(dir) = stack.pop() {
            let Ok(entries) = fs::read_dir(&dir) else {
                continue;
            };
            for entry in entries.flatten() {
                let path = entry.path();
                if path.file_name().and_then(|name| name.to_str()) == Some(".git") {
                    continue;
                }
                if path.is_dir() {
                    stack.push(path);
                } else if path.is_file() {
                    result.push(path);
                }
            }
        }
        result.sort();
        result
    }
}

#[async_trait]
impl Tool for GrepTool {
    fn name(&self) -> &str {
        "Grep"
    }

    fn description(&self) -> &str {
        "Search file contents with regular expressions."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "pattern": {"type": "string"},
                "path": {"type": "string"},
                "glob": {"type": "string"},
                "output_mode": {"type": "string", "enum": ["content", "files_with_matches", "count"]},
                "line_numbers": {"type": "boolean"},
                "case_insensitive": {"type": "boolean"},
                "head_limit": {"type": "number"}
            },
            "required": ["pattern"],
            "additionalProperties": false
        })
    }

    fn read_only(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let pattern = args.get("pattern").and_then(Value::as_str).unwrap_or_default();
        let output_mode = args
            .get("output_mode")
            .and_then(Value::as_str)
            .unwrap_or("files_with_matches");
        let line_numbers = args
            .get("line_numbers")
            .and_then(Value::as_bool)
            .unwrap_or(false);
        let case_insensitive = args
            .get("case_insensitive")
            .and_then(Value::as_bool)
            .unwrap_or(false);
        let head_limit = args.get("head_limit").and_then(Value::as_u64).map(|v| v as usize);
        let search_path = self.resolve_search_path(args.get("path").and_then(Value::as_str));
        let regex = RegexBuilder::new(pattern)
            .case_insensitive(case_insensitive)
            .build()
            .map_err(|error| anyhow::anyhow!("Error: Invalid regex pattern: {error}"))?;
        let mut results = Vec::new();

        for file_path in self.iter_files(&search_path, args.get("glob").and_then(Value::as_str)) {
            let Ok(content) = fs::read_to_string(&file_path) else {
                continue;
            };
            let file_matches: Vec<_> = content
                .lines()
                .enumerate()
                .filter(|(_, line)| regex.is_match(line))
                .collect();
            if file_matches.is_empty() {
                continue;
            }
            match output_mode {
                "count" => results.push(format!("{}:{}", file_path.display(), file_matches.len())),
                "content" => {
                    for (index, line) in file_matches {
                        if line_numbers {
                            results.push(format!("{}:{}:{line}", file_path.display(), index + 1));
                        } else {
                            results.push(format!("{}:{line}", file_path.display()));
                        }
                    }
                }
                _ => results.push(file_path.display().to_string()),
            }
        }

        if let Some(limit) = head_limit {
            results.truncate(limit);
        }
        if results.is_empty() {
            Ok(format!("No matches found for pattern: {pattern}"))
        } else {
            Ok(results.join("\n"))
        }
    }
}

pub struct RepoMapTool {
    workspace_root: PathBuf,
}

impl RepoMapTool {
    pub fn new(workspace_root: impl Into<PathBuf>) -> Self {
        Self {
            workspace_root: workspace_root.into(),
        }
    }

    fn resolve_path(&self, path: Option<&str>) -> std::result::Result<PathBuf, String> {
        let raw = path
            .map(PathBuf::from)
            .unwrap_or_else(|| self.workspace_root.clone());
        if path.is_some() && !raw.is_absolute() {
            return Err(format!("Error: Path must be absolute: {}", path.unwrap_or_default()));
        }
        let resolved = raw
            .canonicalize()
            .unwrap_or_else(|_| normalize_unchecked(&raw));
        if !resolved.starts_with(&self.workspace_root) {
            return Err(format!(
                "Error: Path is outside the workspace: {}",
                path.unwrap_or_default()
            ));
        }
        Ok(resolved)
    }

    fn python_files(&self, target: &Path) -> Vec<PathBuf> {
        if target.is_file() {
            return if target.extension().and_then(|ext| ext.to_str()) == Some("py") {
                vec![target.to_path_buf()]
            } else {
                Vec::new()
            };
        }

        let mut files = Vec::new();
        let mut stack = vec![target.to_path_buf()];
        while let Some(dir) = stack.pop() {
            let Ok(entries) = fs::read_dir(&dir) else {
                continue;
            };
            for entry in entries.flatten() {
                let path = entry.path();
                if repo_map_should_skip(&path) {
                    continue;
                }
                if path.is_dir() {
                    stack.push(path);
                } else if path.extension().and_then(|ext| ext.to_str()) == Some("py") {
                    files.push(path);
                }
            }
        }
        files.sort();
        files
    }
}

#[async_trait]
impl Tool for RepoMapTool {
    fn name(&self) -> &str {
        "RepoMap"
    }

    fn description(&self) -> &str {
        "Builds a structured symbol map for Python files, including classes, methods, functions, imports, and line numbers."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "query": {"type": "string"},
                "limit": {"type": "number"}
            },
            "additionalProperties": false
        })
    }

    fn read_only(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let target = match self.resolve_path(args.get("path").and_then(Value::as_str)) {
            Ok(path) => path,
            Err(error) => return Ok(error),
        };
        let query = args
            .get("query")
            .and_then(Value::as_str)
            .map(|query| query.to_ascii_lowercase())
            .unwrap_or_default();
        let limit = args.get("limit").and_then(Value::as_u64).unwrap_or(200) as usize;
        let mut entries = Vec::new();

        for file_path in self.python_files(&target) {
            let Ok(source) = fs::read_to_string(&file_path) else {
                continue;
            };
            let rel = file_path
                .strip_prefix(&self.workspace_root)
                .unwrap_or(&file_path)
                .display()
                .to_string();
            for item in python_symbols_from_source(&source, &rel) {
                if !query.is_empty() && !item.to_ascii_lowercase().contains(&query) {
                    continue;
                }
                entries.push(item);
                if entries.len() >= limit {
                    return Ok(entries.join("\n"));
                }
            }
        }

        Ok(if entries.is_empty() {
            "No symbols found.".to_string()
        } else {
            entries.join("\n")
        })
    }
}

fn repo_map_should_skip(path: &Path) -> bool {
    path.components()
        .filter_map(|component| component.as_os_str().to_str())
        .any(|part| matches!(part, ".git" | "__pycache__" | ".venv" | "venv"))
}

fn python_symbols_from_source(source: &str, rel: &str) -> Vec<String> {
    let mut entries = Vec::new();
    let mut current_class: Option<(String, usize)> = None;

    for (index, raw_line) in source.lines().enumerate() {
        let line_number = index + 1;
        let indent = raw_line.chars().take_while(|ch| *ch == ' ').count();
        let line = raw_line.trim_start();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        if indent == 0 {
            current_class = None;
            if let Some(name) = parse_python_name(line, "class ") {
                entries.push(format!("{rel}:{line_number} class {name}"));
                current_class = Some((name, indent));
            } else if let Some(name) = parse_python_function_name(line) {
                entries.push(format!("{rel}:{line_number} function {name}"));
            } else if let Some(names) = line.strip_prefix("import ") {
                entries.push(format!("{rel}:{line_number} import {}", clean_import_names(names)));
            } else if let Some(import_from) = parse_import_from(line) {
                entries.push(format!("{rel}:{line_number} import_from {import_from}"));
            }
            continue;
        }

        if let Some((class_name, class_indent)) = &current_class {
            if indent > *class_indent {
                if let Some(method_name) = parse_python_function_name(line) {
                    entries.push(format!("{rel}:{line_number} method {class_name}.{method_name}"));
                }
            }
        }
    }

    entries
}

fn parse_python_function_name(line: &str) -> Option<String> {
    parse_python_name(line, "def ").or_else(|| parse_python_name(line, "async def "))
}

fn parse_python_name(line: &str, prefix: &str) -> Option<String> {
    let rest = line.strip_prefix(prefix)?;
    let end = rest
        .find(|ch: char| !(ch == '_' || ch.is_ascii_alphanumeric()))
        .unwrap_or(rest.len());
    (end > 0).then(|| rest[..end].to_string())
}

fn parse_import_from(line: &str) -> Option<String> {
    let rest = line.strip_prefix("from ")?;
    let (module, names) = rest.split_once(" import ")?;
    Some(format!("{} {}", module.trim(), clean_import_names(names)))
}

fn clean_import_names(names: &str) -> String {
    names
        .split(',')
        .map(|name| name.trim().split_whitespace().next().unwrap_or_default())
        .filter(|name| !name.is_empty())
        .collect::<Vec<_>>()
        .join(", ")
}

fn normalize_unchecked(path: &Path) -> PathBuf {
    let mut result = PathBuf::new();
    for component in path.components() {
        match component {
            std::path::Component::CurDir => {}
            std::path::Component::ParentDir => {
                result.pop();
            }
            other => result.push(other.as_os_str()),
        }
    }
    result
}
