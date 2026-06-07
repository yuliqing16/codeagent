use std::fs;
use std::path::{Path, PathBuf};

use anyhow::Result;

const PROJECT_CONTEXT_FILENAMES: &[&str] = &["AGENTS.md", "CLAUDE.md"];
const SYSTEM_PROMPT_FILENAME: &str = "SYSTEM.md";
const APPEND_SYSTEM_PROMPT_FILENAME: &str = "APPEND_SYSTEM.md";

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct ProjectContext {
    pub root: PathBuf,
    pub system_prompt: Option<String>,
    pub project_docs: Vec<ProjectDoc>,
}

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct ProjectDoc {
    pub name: String,
    pub content: String,
}

pub fn load_project_context(cwd: impl AsRef<Path>) -> Result<ProjectContext> {
    let path = cwd.as_ref();
    let root = nearest_project_root(path);
    let mut context = ProjectContext {
        root: root.clone(),
        system_prompt: load_system_prompt_files(&root),
        project_docs: Vec::new(),
    };
    context.project_docs = load_project_docs_for_path(path, &root);
    Ok(context)
}

fn nearest_project_root(start: &Path) -> PathBuf {
    let mut current = normalize_path(start);
    if current.is_file() {
        current.pop();
    }
    for candidate in std::iter::once(current.as_path()).chain(current.ancestors().skip(1)) {
        if candidate.join(".git").exists() {
            return candidate.to_path_buf();
        }
    }
    current
}

fn load_system_prompt_files(root: &Path) -> Option<String> {
    let config_dir = root.join(".codeflow");
    let replacement = read_text(config_dir.join(SYSTEM_PROMPT_FILENAME)).map(|text| text.trim().to_string());
    let append = read_text(config_dir.join(APPEND_SYSTEM_PROMPT_FILENAME))
        .map(|text| text.trim().to_string())
        .filter(|text| !text.is_empty());

    match (replacement, append) {
        (Some(prompt), Some(append)) => Some(format!("{prompt}\n\n{append}")),
        (Some(prompt), None) => Some(prompt),
        (None, Some(append)) => Some(append),
        (None, None) => None,
    }
}

fn load_project_docs_for_path(path: &Path, root: &Path) -> Vec<ProjectDoc> {
    let leaf = if path.is_dir() {
        normalize_path(path)
    } else {
        normalize_path(path.parent().unwrap_or(path))
    };
    let mut docs = Vec::new();
    for directory in candidate_dirs(root, &leaf) {
        for filename in PROJECT_CONTEXT_FILENAMES {
            let doc_path = directory.join(filename);
            if !doc_path.is_file() {
                continue;
            }
            let Some(content) = read_text(&doc_path) else {
                continue;
            };
            docs.push(ProjectDoc {
                name: doc_name(root, &doc_path),
                content,
            });
        }
    }
    docs
}

fn candidate_dirs(root: &Path, leaf: &Path) -> Vec<PathBuf> {
    let Ok(relative) = leaf.strip_prefix(root) else {
        return vec![root.to_path_buf()];
    };
    let mut dirs = vec![root.to_path_buf()];
    let mut current = root.to_path_buf();
    for part in relative.components() {
        current.push(part.as_os_str());
        dirs.push(current.clone());
    }
    dirs
}

fn doc_name(root: &Path, doc_path: &Path) -> String {
    doc_path
        .strip_prefix(root)
        .unwrap_or(doc_path)
        .display()
        .to_string()
}

fn read_text(path: impl AsRef<Path>) -> Option<String> {
    fs::read_to_string(path).ok()
}

fn normalize_path(path: &Path) -> PathBuf {
    path.canonicalize().unwrap_or_else(|_| {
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
    })
}
