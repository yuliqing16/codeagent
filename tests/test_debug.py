from codeflow import debug


def read_debug_log(tmp_path):
    return (tmp_path / "debug.txt").read_text(encoding="utf-8")


def test_model_request_logs_diagnostic_metadata(tmp_path):
    debug.enable_debug(str(tmp_path))
    try:
        debug.log_model_request(
            messages=[
                {"role": "system", "content": "system prompt"},
                {"role": "user", "content": "hello"},
            ],
            model="openai/gpt-4o",
            tools=[
                {
                    "type": "function",
                    "function": {"name": "Read", "parameters": {}},
                }
            ],
            metadata={
                "endpoint_id": "openai",
                "endpoint_name": "OpenAI",
                "protocol": "chat",
                "url": "https://api.openai.example/v1/chat/completions",
                "request_params": {"temperature": 0.2, "api_key": "sk-secretsecretsecretsecret"},
            },
            token_estimate=1234,
        )
    finally:
        debug.disable_debug()

    log = read_debug_log(tmp_path)
    assert "endpoint_id" in log
    assert "openai" in log
    assert "protocol" in log
    assert "Estimated request tokens: 1234" in log
    assert "Messages (2)" in log
    assert "Tools available (1): ['Read']" in log
    assert "sk-secretsecretsecretsecret" not in log
    assert "[REDACTED]" in log


def test_model_response_logs_finish_reason_and_tool_summary(tmp_path):
    debug.enable_debug(str(tmp_path))
    try:
        debug.log_model_response(
            "I'll inspect that.",
            reasoning="Need to read the file.",
            finish_reason="tool_calls",
            tool_calls=[
                {
                    "id": "call_1",
                    "name": "Read",
                    "arguments": "{\"file_path\": \"codeflow/debug.py\"}",
                }
            ],
            elapsed_ms=42.5,
        )
    finally:
        debug.disable_debug()

    log = read_debug_log(tmp_path)
    assert "Finish reason: tool_calls" in log
    assert "Elapsed: 42.50ms" in log
    assert "Content chars: 18" in log
    assert "Reasoning chars: 22" in log
    assert "Tool calls (1):" in log
    assert "call_1" in log
    assert "Read" in log
    assert "arguments_chars" in log


def test_api_lifecycle_and_retry_logs_are_structured(tmp_path):
    debug.enable_debug(str(tmp_path))
    try:
        debug.log_api_request(
            {
                "endpoint_id": "local",
                "endpoint_name": "Local",
                "protocol": "responses",
                "method": "POST",
                "url": "http://localhost:8000/v1/responses",
                "model": "gpt-test",
                "stream": True,
                "message_count": 3,
                "tool_count": 2,
                "estimated_input_tokens": 99,
            }
        )
        debug.log_api_response(
            {
                "endpoint_id": "local",
                "status_code": 200,
                "elapsed_ms": 12.34,
                "completed": True,
                "reported_usage": {"prompt_tokens": 10},
            }
        )
        debug.log_retry(
            error=TimeoutError("network stalled"),
            attempt=1,
            max_attempts=3,
            wait_seconds=0.5,
            retry_after=None,
        )
    finally:
        debug.disable_debug()

    log = read_debug_log(tmp_path)
    assert "API REQUEST" in log
    assert "estimated_input_tokens" in log
    assert "API RESPONSE" in log
    assert "reported_usage" in log
    assert "RETRY" in log
    assert "network stalled" in log


def test_tool_result_logs_size_truncation_and_sanitizes(tmp_path):
    debug.enable_debug(str(tmp_path))
    try:
        debug.log_tool_result(
            "Bash",
            "sk-secretsecretsecretsecret\n" + ("x" * 2500),
            7.0,
            "call_tool",
        )
    finally:
        debug.disable_debug()

    log = read_debug_log(tmp_path)
    assert "Result chars:" in log
    assert "[truncated" in log
    assert "sk-secretsecretsecretsecret" not in log
    assert "[REDACTED]" in log
