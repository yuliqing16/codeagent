use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::SystemTime;

use anyhow::Result;
use async_trait::async_trait;
use regex::Regex;
use serde_json::{Value, json};

use crate::tools::Tool;

const MAX_LINE_LENGTH: usize = 2000;

#[derive(Clone, Default)]
pub struct FileState {
    read_paths: Arc<Mutex<HashSet<PathBuf>>>,
    read_mtimes: Arc<Mutex<HashMap<PathBuf, SystemTime>>>,
    baseline: Arc<Mutex<HashMap<PathBuf, Option<String>>>>,
}

impl FileState {
    fn capture_baseline(&self, path: &Path) {
        let Ok(mut baseline) = self.baseline.lock() else {
            return;
        };
        if baseline.contains_key(path) {
            return;
        }
        let content = fs::read_to_string(path).ok();
        baseline.insert(path.to_path_buf(), content);
    }

    fn mark_read(&self, path: &Path) {
        self.capture_baseline(path);
        if let Ok(mut paths) = self.read_paths.lock() {
            paths.insert(path.to_path_buf());
        }
        if let Ok(metadata) = path.metadata() {
            if let Ok(mtime) = metadata.modified() {
                if let Ok(mut mtimes) = self.read_mtimes.lock() {
                    mtimes.insert(path.to_path_buf(), mtime);
                }
            }
        }
    }

    fn was_read(&self, path: &Path) -> bool {
        self.read_paths
            .lock()
            .is_ok_and(|paths| paths.contains(path))
    }

    fn externally_modified(&self, path: &Path) -> bool {
        let Ok(mtime) = path.metadata().and_then(|metadata| metadata.modified()) else {
            return false;
        };
        self.read_mtimes
            .lock()
            .ok()
            .and_then(|mtimes| mtimes.get(path).copied())
            .is_some_and(|read_mtime| mtime > read_mtime)
    }

    fn baseline_keys(&self) -> Vec<PathBuf> {
        self.baseline
            .lock()
            .map(|baseline| baseline.keys().cloned().collect())
            .unwrap_or_default()
    }

    fn baseline_content(&self, path: &Path) -> Option<Option<String>> {
        self.baseline
            .lock()
            .ok()
            .and_then(|baseline| baseline.get(path).cloned())
    }
}

fn resolve_workspace_path(
    workspace_root: &Path,
    path: &str,
    restrict_write_outside_workspace: bool,
) -> std::result::Result<PathBuf, String> {
    let raw = PathBuf::from(path);
    let resolved = if raw.is_absolute() {
        raw
    } else {
        workspace_root.join(raw)
    };
    let resolved = resolved
        .canonicalize()
        .unwrap_or_else(|_| normalize_unchecked(&resolved));
    if restrict_write_outside_workspace && !resolved.starts_with(workspace_root) {
        return Err(format!("Error: Cannot write to path outside the workspace: {path}"));
    }
    Ok(resolved)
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

fn short_workspace_path(path: &Path, workspace_root: &Path) -> String {
    path.strip_prefix(workspace_root)
        .map(|path| path.display().to_string())
        .unwrap_or_else(|_| path.file_name().and_then(|name| name.to_str()).unwrap_or("").to_string())
}

fn is_strict(security_level: &str) -> bool {
    security_level.eq_ignore_ascii_case("strict")
}

pub struct ReadTool {
    workspace_root: PathBuf,
    state: FileState,
}

impl ReadTool {
    pub fn new(workspace_root: impl Into<PathBuf>, state: FileState) -> Self {
        Self {
            workspace_root: workspace_root.into(),
            state,
        }
    }
}

#[async_trait]
impl Tool for ReadTool {
    fn name(&self) -> &str {
        "Read"
    }

    fn description(&self) -> &str {
        "Reads a UTF-8 file from the local filesystem with line numbers and a metadata header."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "offset": {"type": "integer"},
                "limit": {"type": "integer"},
                "token_budget": {"type": "integer"}
            },
            "required": ["file_path"],
            "additionalProperties": false
        })
    }

    fn read_only(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let file_path = args.get("file_path").and_then(Value::as_str).unwrap_or_default();
        let offset = args.get("offset").and_then(Value::as_u64).map(|value| value as usize);
        let limit = args.get("limit").and_then(Value::as_u64).map(|value| value as usize);
        let Ok(path) = resolve_workspace_path(&self.workspace_root, file_path, false) else {
            return Ok(format!("Error: Invalid path: {file_path}"));
        };
        if !path.exists() {
            return Ok(format!("Error: File not found: {file_path}"));
        }
        if !path.is_file() {
            return Ok(format!("Error: Not a file: {file_path}"));
        }
        let content = match fs::read_to_string(&path) {
            Ok(content) => content,
            Err(error) => return Ok(format!("Error: File is not valid UTF-8 ({error})")),
        };
        let lines: Vec<_> = content.lines().collect();
        self.state.mark_read(&path);

        let start = offset.unwrap_or(1).max(1);
        let end = limit
            .map(|limit| start.saturating_add(limit).saturating_sub(1))
            .unwrap_or(lines.len());
        let mut result = vec![format!(
            "# File: {} | Lines: {}",
            short_workspace_path(&path, &self.workspace_root),
            lines.len()
        )];
        for (index, line) in lines.iter().enumerate() {
            let line_number = index + 1;
            if line_number < start || line_number > end {
                continue;
            }
            let rendered = if line.len() > MAX_LINE_LENGTH {
                format!("{}... (truncated)", &line[..MAX_LINE_LENGTH])
            } else {
                (*line).to_string()
            };
            result.push(format!("{line_number}: {rendered}"));
        }
        Ok(result.join("\n"))
    }
}

pub struct ReadBatchTool {
    workspace_root: PathBuf,
    state: FileState,
}

impl ReadBatchTool {
    pub fn new(workspace_root: impl Into<PathBuf>, state: FileState) -> Self {
        Self {
            workspace_root: workspace_root.into(),
            state,
        }
    }
}

#[async_trait]
impl Tool for ReadBatchTool {
    fn name(&self) -> &str {
        "ReadBatch"
    }

    fn description(&self) -> &str {
        "Reads multiple UTF-8 files and returns one section per file."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "file_paths": {"type": "array", "items": {"type": "string"}},
                "offset": {"type": "integer"},
                "limit": {"type": "integer"},
                "token_budget": {"type": "integer"}
            },
            "required": ["file_paths"],
            "additionalProperties": false
        })
    }

    fn read_only(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let file_paths: Vec<String> = args
            .get("file_paths")
            .and_then(Value::as_array)
            .into_iter()
            .flatten()
            .filter_map(Value::as_str)
            .map(ToString::to_string)
            .collect();
        if file_paths.is_empty() {
            return Ok("Error: file_paths must be a non-empty list".to_string());
        }

        let read = ReadTool::new(&self.workspace_root, self.state.clone());
        let mut sections = Vec::new();
        for file_path in file_paths {
            let mut read_args = json!({"file_path": file_path});
            if let Some(offset) = args.get("offset") {
                read_args["offset"] = offset.clone();
            }
            if let Some(limit) = args.get("limit") {
                read_args["limit"] = limit.clone();
            }
            if let Some(token_budget) = args.get("token_budget") {
                read_args["token_budget"] = token_budget.clone();
            }
            sections.push(read.execute(read_args).await?);
        }
        Ok(sections.join("\n---\n"))
    }
}

pub struct WriteTool {
    workspace_root: PathBuf,
    state: FileState,
    security_level: String,
}

impl WriteTool {
    pub fn new(
        workspace_root: impl Into<PathBuf>,
        state: FileState,
        security_level: impl Into<String>,
    ) -> Self {
        Self {
            workspace_root: workspace_root.into(),
            state,
            security_level: security_level.into(),
        }
    }
}

#[async_trait]
impl Tool for WriteTool {
    fn name(&self) -> &str {
        "Write"
    }

    fn description(&self) -> &str {
        "Writes a file to the local filesystem."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "content": {"type": "string"}
            },
            "required": ["file_path", "content"],
            "additionalProperties": false
        })
    }

    fn mutates_files(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let file_path = args.get("file_path").and_then(Value::as_str).unwrap_or_default();
        let content = args.get("content").and_then(Value::as_str).unwrap_or_default();
        let path = match resolve_workspace_path(&self.workspace_root, file_path, true) {
            Ok(path) => path,
            Err(error) => return Ok(error),
        };
        let exists = path.exists();
        self.state.capture_baseline(&path);
        if is_strict(&self.security_level) && exists && !self.state.was_read(&path) {
            return Ok(format!("Error: Use the Read tool first before writing existing file: {file_path}"));
        }
        if is_strict(&self.security_level) && exists && self.state.externally_modified(&path) {
            return Ok(format!("Error: File was modified externally since last Read: {file_path}. Re-read the file before writing."));
        }
        if let Some(parent) = path.parent() {
            fs::create_dir_all(parent)?;
        }
        fs::write(&path, content)?;
        self.state.mark_read(&path);
        Ok(format!("Success: Wrote {} characters to {}", content.len(), path.display()))
    }
}

pub struct LsTool {
    workspace_root: PathBuf,
}

impl LsTool {
    pub fn new(workspace_root: impl Into<PathBuf>) -> Self {
        Self {
            workspace_root: workspace_root.into(),
        }
    }
}

#[async_trait]
impl Tool for LsTool {
    fn name(&self) -> &str {
        "LS"
    }

    fn description(&self) -> &str {
        "Lists files and directories in a given path."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "ignore": {"type": "array", "items": {"type": "string"}}
            },
            "required": ["path"],
            "additionalProperties": false
        })
    }

    fn read_only(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let path_arg = args.get("path").and_then(Value::as_str).unwrap_or(".");
        let path = match resolve_workspace_path(&self.workspace_root, path_arg, false) {
            Ok(path) => path,
            Err(error) => return Ok(error),
        };
        if !path.exists() {
            return Ok(format!("Error: Directory not found: {path_arg}"));
        }
        if !path.is_dir() {
            return Ok(format!("Error: Not a directory: {path_arg}"));
        }
        let ignores: Vec<String> = args
            .get("ignore")
            .and_then(Value::as_array)
            .into_iter()
            .flatten()
            .filter_map(Value::as_str)
            .map(ToString::to_string)
            .collect();
        let mut items = Vec::new();
        for entry in fs::read_dir(path)? {
            let entry = entry?;
            let name = entry.file_name().to_string_lossy().to_string();
            if ignores.iter().any(|ignore| glob_match(ignore, &name)) {
                continue;
            }
            let suffix = if entry.path().is_dir() { "/" } else { "" };
            items.push(format!("{name}{suffix}"));
        }
        items.sort();
        Ok(if items.is_empty() {
            "(empty directory)".to_string()
        } else {
            items.join("\n")
        })
    }
}

pub struct EditTool {
    workspace_root: PathBuf,
    state: FileState,
    security_level: String,
}

impl EditTool {
    pub fn new(
        workspace_root: impl Into<PathBuf>,
        state: FileState,
        security_level: impl Into<String>,
    ) -> Self {
        Self {
            workspace_root: workspace_root.into(),
            state,
            security_level: security_level.into(),
        }
    }

    fn edit_content(
        content: &str,
        old_string: &str,
        new_string: &str,
        replace_all: bool,
        file_path: &str,
    ) -> std::result::Result<(String, usize), String> {
        if old_string == new_string {
            return Err("Error: old_string and new_string must differ (no-op edit)".to_string());
        }
        let occurrences = content.matches(old_string).count();
        if occurrences == 0 {
            return Err(format!("Error: old_string not found in {file_path}"));
        }
        if occurrences > 1 && !replace_all {
            return Err(format!(
                "Error: old_string appears {occurrences} times in {file_path}; provide a longer unique snippet or pass replace_all=true."
            ));
        }
        let replaced = if replace_all {
            content.replace(old_string, new_string)
        } else {
            content.replacen(old_string, new_string, 1)
        };
        Ok((replaced, if replace_all { occurrences } else { 1 }))
    }
}

#[async_trait]
impl Tool for EditTool {
    fn name(&self) -> &str {
        "Edit"
    }

    fn description(&self) -> &str {
        "Performs an exact string replacement in a file."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "old_string": {"type": "string"},
                "new_string": {"type": "string"},
                "replace_all": {"type": "boolean"}
            },
            "required": ["file_path", "old_string", "new_string"],
            "additionalProperties": false
        })
    }

    fn mutates_files(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let file_path = args.get("file_path").and_then(Value::as_str).unwrap_or_default();
        let old_string = args.get("old_string").and_then(Value::as_str).unwrap_or_default();
        let new_string = args.get("new_string").and_then(Value::as_str).unwrap_or_default();
        let replace_all = args.get("replace_all").and_then(Value::as_bool).unwrap_or(false);
        let path = match resolve_workspace_path(&self.workspace_root, file_path, true) {
            Ok(path) => path,
            Err(error) => return Ok(error),
        };
        if !path.exists() {
            return Ok(format!("Error: File not found: {file_path}"));
        }
        self.state.capture_baseline(&path);
        if is_strict(&self.security_level) && !self.state.was_read(&path) {
            return Ok(format!("Error: Use the Read tool first before editing: {file_path}"));
        }
        if is_strict(&self.security_level) && self.state.externally_modified(&path) {
            return Ok(format!("Error: File was modified externally since last Read: {file_path}. Re-read the file before editing."));
        }
        let content = fs::read_to_string(&path)?;
        let (new_content, replaced) =
            match Self::edit_content(&content, old_string, new_string, replace_all, file_path) {
                Ok(result) => result,
                Err(error) => return Ok(error),
            };
        fs::write(&path, new_content)?;
        self.state.mark_read(&path);
        Ok(format!(
            "Success: Edited {file_path} ({replaced} replacement{})",
            if replaced == 1 { "" } else { "s" }
        ))
    }
}

pub struct MultiEditTool {
    workspace_root: PathBuf,
    state: FileState,
    security_level: String,
}

impl MultiEditTool {
    pub fn new(
        workspace_root: impl Into<PathBuf>,
        state: FileState,
        security_level: impl Into<String>,
    ) -> Self {
        Self {
            workspace_root: workspace_root.into(),
            state,
            security_level: security_level.into(),
        }
    }
}

#[async_trait]
impl Tool for MultiEditTool {
    fn name(&self) -> &str {
        "MultiEdit"
    }

    fn description(&self) -> &str {
        "Applies multiple exact string replacements to a single file atomically."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "edits": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "old_string": {"type": "string"},
                            "new_string": {"type": "string"},
                            "replace_all": {"type": "boolean"}
                        },
                        "required": ["old_string", "new_string"],
                        "additionalProperties": false
                    }
                }
            },
            "required": ["file_path", "edits"],
            "additionalProperties": false
        })
    }

    fn mutates_files(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let file_path = args.get("file_path").and_then(Value::as_str).unwrap_or_default();
        let edits = args.get("edits").and_then(Value::as_array).cloned().unwrap_or_default();
        if edits.is_empty() {
            return Ok("Error: edits must be a non-empty list".to_string());
        }
        let path = match resolve_workspace_path(&self.workspace_root, file_path, true) {
            Ok(path) => path,
            Err(error) => return Ok(error),
        };
        if !path.exists() {
            return Ok(format!("Error: File not found: {file_path}"));
        }
        self.state.capture_baseline(&path);
        if is_strict(&self.security_level) && !self.state.was_read(&path) {
            return Ok(format!("Error: Use the Read tool first before editing: {file_path}"));
        }
        let original = fs::read_to_string(&path)?;
        let mut content = original;
        let mut replacements = 0;
        for edit in edits {
            let old_string = edit.get("old_string").and_then(Value::as_str).unwrap_or_default();
            let new_string = edit.get("new_string").and_then(Value::as_str).unwrap_or_default();
            let replace_all = edit.get("replace_all").and_then(Value::as_bool).unwrap_or(false);
            let (new_content, replaced) =
                match EditTool::edit_content(&content, old_string, new_string, replace_all, file_path) {
                    Ok(result) => result,
                    Err(error) => return Ok(error),
                };
            content = new_content;
            replacements += replaced;
        }
        fs::write(&path, content)?;
        self.state.mark_read(&path);
        Ok(format!(
            "Success: Edited {file_path} ({replacements} replacement{})",
            if replacements == 1 { "" } else { "s" }
        ))
    }
}

pub struct DiffTool {
    workspace_root: PathBuf,
    state: FileState,
}

impl DiffTool {
    pub fn new(workspace_root: impl Into<PathBuf>, state: FileState) -> Self {
        Self {
            workspace_root: workspace_root.into(),
            state,
        }
    }
}

#[async_trait]
impl Tool for DiffTool {
    fn name(&self) -> &str {
        "Diff"
    }

    fn description(&self) -> &str {
        "Shows a unified diff for files relative to the first snapshot observed by CodeFlow."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "file_path": {"type": "string"}
            },
            "additionalProperties": false
        })
    }

    fn read_only(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let paths = if let Some(file_path) = args.get("file_path").and_then(Value::as_str) {
            match resolve_workspace_path(&self.workspace_root, file_path, false) {
                Ok(path) => vec![path],
                Err(error) => return Ok(error),
            }
        } else {
            self.state
                .baseline_keys()
                .into_iter()
                .filter(|path| path.starts_with(&self.workspace_root))
                .collect()
        };

        let mut chunks = Vec::new();
        for path in paths {
            self.state.capture_baseline(&path);
            let baseline = self.state.baseline_content(&path).flatten();
            let current = fs::read_to_string(&path).ok();
            if baseline == current {
                continue;
            }
            let rel = short_workspace_path(&path, &self.workspace_root);
            chunks.extend(simple_unified_diff(
                &format!("baseline/{rel}"),
                &format!("current/{rel}"),
                baseline.as_deref().unwrap_or_default(),
                current.as_deref().unwrap_or_default(),
            ));
        }
        Ok(if chunks.is_empty() {
            "No changes tracked.".to_string()
        } else {
            chunks.join("\n")
        })
    }
}

pub struct RevertOwnChangesTool {
    workspace_root: PathBuf,
    state: FileState,
}

impl RevertOwnChangesTool {
    pub fn new(workspace_root: impl Into<PathBuf>, state: FileState) -> Self {
        Self {
            workspace_root: workspace_root.into(),
            state,
        }
    }
}

#[async_trait]
impl Tool for RevertOwnChangesTool {
    fn name(&self) -> &str {
        "RevertOwnChanges"
    }

    fn description(&self) -> &str {
        "Reverts a file to the snapshot captured when CodeFlow first read or edited it."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "file_path": {"type": "string"}
            },
            "required": ["file_path"],
            "additionalProperties": false
        })
    }

    fn mutates_files(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let file_path = args.get("file_path").and_then(Value::as_str).unwrap_or_default();
        let path = match resolve_workspace_path(&self.workspace_root, file_path, true) {
            Ok(path) => path,
            Err(error) => return Ok(error),
        };
        let Some(baseline) = self.state.baseline_content(&path) else {
            return Ok(format!("Error: No CodeFlow snapshot recorded for {file_path}"));
        };
        match baseline {
            Some(content) => {
                if let Some(parent) = path.parent() {
                    fs::create_dir_all(parent)?;
                }
                fs::write(&path, content)?;
                self.state.mark_read(&path);
                Ok(format!("Reverted {}", path.display()))
            }
            None => {
                if path.exists() {
                    fs::remove_file(&path)?;
                }
                Ok(format!(
                    "Reverted {} by deleting file created during this session",
                    path.display()
                ))
            }
        }
    }
}

pub struct PatchApplyTool {
    workspace_root: PathBuf,
    state: FileState,
}

impl PatchApplyTool {
    pub fn new(workspace_root: impl Into<PathBuf>, state: FileState) -> Self {
        Self {
            workspace_root: workspace_root.into(),
            state,
        }
    }
}

#[async_trait]
impl Tool for PatchApplyTool {
    fn name(&self) -> &str {
        "PatchApply"
    }

    fn description(&self) -> &str {
        "Applies a unified diff patch to files inside the workspace."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "patch": {"type": "string"}
            },
            "required": ["patch"],
            "additionalProperties": false
        })
    }

    fn mutates_files(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let patch = args.get("patch").and_then(Value::as_str).unwrap_or_default();
        match self.apply_patch(patch) {
            Ok(count) => Ok(format!(
                "Applied patch to {count} file{}",
                if count == 1 { "" } else { "s" }
            )),
            Err(error) => Ok(format!("Error applying patch: {error}")),
        }
    }
}

impl PatchApplyTool {
    fn apply_patch(&self, patch: &str) -> std::result::Result<usize, String> {
        let file_patches = parse_unified_patch(patch)?;
        if file_patches.is_empty() {
            return Err("No file hunks found in patch".to_string());
        }

        let mut updated = Vec::new();
        for (relative_path, hunks) in file_patches {
            let path = resolve_workspace_path(&self.workspace_root, &relative_path, true)?;
            self.state.capture_baseline(&path);
            let original = if path.exists() {
                fs::read_to_string(&path).map_err(|error| error.to_string())?
            } else {
                String::new()
            };
            let content = apply_hunks(&original, &hunks)?;
            updated.push((path, content));
        }

        let count = updated.len();
        for (path, content) in updated {
            if let Some(parent) = path.parent() {
                fs::create_dir_all(parent).map_err(|error| error.to_string())?;
            }
            fs::write(&path, content).map_err(|error| error.to_string())?;
            self.state.mark_read(&path);
        }
        Ok(count)
    }
}

pub struct FormatTool {
    workspace_root: PathBuf,
    state: FileState,
}

impl FormatTool {
    pub fn new(workspace_root: impl Into<PathBuf>, state: FileState) -> Self {
        Self {
            workspace_root: workspace_root.into(),
            state,
        }
    }
}

#[async_trait]
impl Tool for FormatTool {
    fn name(&self) -> &str {
        "Format"
    }

    fn description(&self) -> &str {
        "Formats a source file inside the workspace with lightweight built-in formatters."
    }

    fn parameters(&self) -> Value {
        json!({
            "type": "object",
            "properties": {
                "file_path": {"type": "string"}
            },
            "required": ["file_path"],
            "additionalProperties": false
        })
    }

    fn mutates_files(&self) -> bool {
        true
    }

    async fn execute(&self, args: Value) -> Result<String> {
        let file_path = args.get("file_path").and_then(Value::as_str).unwrap_or_default();
        let raw = PathBuf::from(file_path);
        if !raw.is_absolute() {
            return Ok(format!("Error: Path must be absolute: {file_path}"));
        }
        let path = match resolve_workspace_path(&self.workspace_root, file_path, true) {
            Ok(path) => path,
            Err(error) => return Ok(error),
        };
        if !path.exists() {
            return Ok(format!("Error: File not found: {file_path}"));
        }
        let suffix = path.extension().and_then(|value| value.to_str()).unwrap_or_default();
        if suffix != "py" {
            let rendered = if suffix.is_empty() {
                "this file type".to_string()
            } else {
                format!(".{suffix}")
            };
            return Ok(format!("Error: No built-in formatter for {rendered}"));
        }

        self.state.capture_baseline(&path);
        let original = match fs::read_to_string(&path) {
            Ok(content) => content,
            Err(error) => return Ok(format!("Error formatting file: {error}")),
        };
        let formatted = format_python(&original);
        if let Err(error) = fs::write(&path, formatted) {
            return Ok(format!("Error formatting file: {error}"));
        }
        self.state.mark_read(&path);
        Ok(format!("Formatted {}", path.display()))
    }
}

fn glob_match(pattern: &str, value: &str) -> bool {
    if pattern == value {
        return true;
    }
    if let Some(suffix) = pattern.strip_prefix('*') {
        return value.ends_with(suffix);
    }
    if let Some(prefix) = pattern.strip_suffix('*') {
        return value.starts_with(prefix);
    }
    false
}

fn simple_unified_diff(from_file: &str, to_file: &str, before: &str, after: &str) -> Vec<String> {
    let before_lines: Vec<_> = before.lines().collect();
    let after_lines: Vec<_> = after.lines().collect();
    let mut lines = vec![
        format!("--- {from_file}"),
        format!("+++ {to_file}"),
        format!("@@ -1,{} +1,{} @@", before_lines.len(), after_lines.len()),
    ];
    for line in before_lines {
        lines.push(format!("-{line}"));
    }
    for line in after_lines {
        lines.push(format!("+{line}"));
    }
    lines
}

fn clean_patch_path(raw: &str) -> String {
    let mut path = raw.trim().split('\t').next().unwrap_or_default().to_string();
    if path.starts_with("a/") || path.starts_with("b/") {
        path = path[2..].to_string();
    }
    path
}

fn parse_unified_patch(patch: &str) -> std::result::Result<Vec<(String, Vec<Vec<String>>)>, String> {
    let lines: Vec<&str> = patch.lines().collect();
    let mut result = Vec::new();
    let mut index = 0;

    while index < lines.len() {
        if !lines[index].starts_with("--- ") {
            index += 1;
            continue;
        }
        index += 1;
        if index >= lines.len() || !lines[index].starts_with("+++ ") {
            return Err("Malformed patch: missing +++ file header".to_string());
        }
        let relative_path = clean_patch_path(&lines[index][4..]);
        index += 1;
        let mut hunks = Vec::new();
        while index < lines.len() && !lines[index].starts_with("--- ") {
            if lines[index].starts_with("@@ ") {
                let mut hunk = vec![lines[index].to_string()];
                index += 1;
                while index < lines.len()
                    && !lines[index].starts_with("@@ ")
                    && !lines[index].starts_with("--- ")
                {
                    hunk.push(lines[index].to_string());
                    index += 1;
                }
                hunks.push(hunk);
            } else {
                index += 1;
            }
        }
        result.push((relative_path, hunks));
    }

    Ok(result)
}

fn format_python(source: &str) -> String {
    let mut lines = Vec::new();
    for raw_line in source.lines() {
        let mut stripped = raw_line.trim_end().to_string();
        if !stripped.is_empty() && !stripped.trim_start().starts_with('#') {
            let leading_len = stripped.len() - stripped.trim_start().len();
            let leading = stripped[..leading_len].to_string();
            let mut body = stripped[leading_len..].to_string();
            if body.contains('=')
                && !body.contains("==")
                && !body.contains("!=")
                && !body.contains("<=")
                && !body.contains(">=")
            {
                let mut parts = body.splitn(2, '=');
                let left = parts.next().unwrap_or_default().trim();
                let right = parts.next().unwrap_or_default().trim();
                if is_python_identifier(left) {
                    body = format!("{left} = {right}");
                }
            }
            stripped = format!("{leading}{body}");
        }
        lines.push(stripped);
    }
    let mut output = lines.join("\n").trim_end().to_string();
    output.push('\n');
    output
}

fn is_python_identifier(value: &str) -> bool {
    let mut chars = value.chars();
    let Some(first) = chars.next() else {
        return false;
    };
    if first != '_' && !first.is_ascii_alphabetic() {
        return false;
    }
    chars.all(|ch| ch == '_' || ch.is_ascii_alphanumeric())
}

fn apply_hunks(original: &str, hunks: &[Vec<String>]) -> std::result::Result<String, String> {
    let lines: Vec<&str> = original.lines().collect();
    let mut output: Vec<String> = Vec::new();
    let mut source_index = 0;
    let mut trailing_newline = original.ends_with('\n');
    let hunk_re = Regex::new(r"@@ -(?P<old_start>\d+)(?:,\d+)? \+(?P<new_start>\d+)(?:,\d+)? @@")
        .map_err(|error| error.to_string())?;

    for hunk in hunks {
        let header = hunk.first().ok_or_else(|| "Malformed empty hunk".to_string())?;
        let captures = hunk_re
            .captures(header)
            .ok_or_else(|| format!("Malformed hunk header: {header}"))?;
        let old_start = captures["old_start"]
            .parse::<usize>()
            .map_err(|error| error.to_string())?
            .saturating_sub(1);
        if old_start < source_index {
            return Err("Overlapping hunks are not supported".to_string());
        }
        output.extend(lines[source_index..old_start].iter().map(|line| (*line).to_string()));
        source_index = old_start;
        let mut last_output_marker = None;

        for raw in hunk.iter().skip(1) {
            if raw.is_empty() {
                return Err("Malformed empty patch line".to_string());
            }
            if raw == r"\ No newline at end of file" {
                if matches!(last_output_marker, Some(' ') | Some('+')) {
                    trailing_newline = false;
                }
                continue;
            }
            let mut chars = raw.chars();
            let marker = chars.next().unwrap_or_default();
            let value = chars.as_str();
            match marker {
                ' ' => {
                    if source_index >= lines.len() || lines[source_index] != value {
                        return Err(format!("Patch context mismatch: {value}"));
                    }
                    output.push(lines[source_index].to_string());
                    source_index += 1;
                    trailing_newline = true;
                    last_output_marker = Some(marker);
                }
                '-' => {
                    if source_index >= lines.len() || lines[source_index] != value {
                        return Err(format!("Patch removal mismatch: {value}"));
                    }
                    source_index += 1;
                    last_output_marker = Some(marker);
                }
                '+' => {
                    output.push(value.to_string());
                    trailing_newline = true;
                    last_output_marker = Some(marker);
                }
                _ => return Err(format!("Unknown patch marker: {marker}")),
            }
        }
    }

    let tail = &lines[source_index..];
    output.extend(tail.iter().map(|line| (*line).to_string()));
    if !tail.is_empty() {
        trailing_newline = original.ends_with('\n');
    }

    let suffix = if !output.is_empty() && trailing_newline { "\n" } else { "" };
    Ok(format!("{}{suffix}", output.join("\n")))
}
