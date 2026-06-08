//! Evaluation system for coding-agent tasks

pub mod runner;

pub use runner::{
    Agent, AgentFactory, EvalResult, EvalTask, format_eval_report, load_eval_tasks,
    run_eval_tasks, write_eval_report,
};
