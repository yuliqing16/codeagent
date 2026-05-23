from codeflow.agent.prompt_builder import (
    DEFAULT_SECTION_KEYS,
    DEFAULT_SYSTEM_PROMPT,
    PromptBuilder,
    PromptSection,
    build_default_system_prompt,
)


def test_default_prompt_builder_uses_stable_section_order():
    assert DEFAULT_SECTION_KEYS == (
        "identity",
        "simple_safety",
        "tone",
        "engineering",
        "tool_policy",
        "project_instructions",
        "skills",
        "environment",
        "code_references",
    )


def test_default_prompt_preserves_dynamic_placeholders():
    prompt = build_default_system_prompt()

    assert "${AVAILABLE_SKILLS}" in prompt
    assert "${Working directory}" in prompt
    assert "${Is directory a git repo}" in prompt
    assert "${Platform}" in prompt
    assert "${Today's date}" in prompt


def test_prompt_builder_can_select_and_append_sections():
    builder = PromptBuilder()

    prompt = builder.build(
        include=["identity", "tool_policy"],
        append=[PromptSection("custom", "# Custom\n- Extra rule.")],
    )

    assert prompt.startswith("You are an expert coding assistant")
    assert "# Tool usage policy" in prompt
    assert "# Custom" in prompt
    assert "# Simple safety" not in prompt


def test_default_prompt_is_pi_style_and_not_permission_heavy():
    prompt = build_default_system_prompt()

    assert "minimal terminal coding harness" in prompt
    assert "simple safety" in prompt.lower()
    assert "permission popups" not in prompt.lower()
    assert "Use TodoWrite" not in prompt
    assert "Use the Agent tool" not in prompt


def test_default_system_prompt_is_builder_output():
    assert DEFAULT_SYSTEM_PROMPT == build_default_system_prompt()
