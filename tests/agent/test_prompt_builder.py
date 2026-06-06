from codeflow.agent.prompt_builder import (
    DEFAULT_SECTION_KEYS,
    DEFAULT_SYSTEM_PROMPT,
    ENVIRONMENT_TEMPLATE,
    PromptBuilder,
    PromptSection,
    build_default_system_prompt,
)


def test_default_prompt_builder_uses_stable_section_order():
    # DEFAULT_SECTION_KEYS still includes all sections (for backward compat)
    # but the stable prompt builder excludes environment to maximise cache hits.
    assert DEFAULT_SECTION_KEYS == (
        "identity",
        "simple_safety",
        "tone",
        "engineering",
        "tool_policy",
        "project_instructions",
        "skills",
        "code_references",
        "environment",
    )


def test_default_prompt_preserves_dynamic_placeholders():
    prompt = build_default_system_prompt()

    # AVAILABLE_SKILLS is still in the stable system prompt
    assert "${AVAILABLE_SKILLS}" in prompt
    # Environment placeholders are now in the separate ENVIRONMENT_TEMPLATE,
    # NOT in the stable system prompt (to maximise KV-cache hits).
    assert "${Working directory}" not in prompt
    assert "${Is directory a git repo}" not in prompt
    assert "${Platform}" not in prompt
    assert "${Today's date}" not in prompt
    # But they must exist in the environment template
    assert "${Working directory}" in ENVIRONMENT_TEMPLATE
    assert "${Is directory a git repo}" in ENVIRONMENT_TEMPLATE
    assert "${Platform}" in ENVIRONMENT_TEMPLATE
    assert "${Today's date}" in ENVIRONMENT_TEMPLATE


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


def test_tool_policy_tells_model_not_to_guess_absolute_workspace_paths():
    prompt = build_default_system_prompt()

    assert "Do not invent absolute paths" in prompt
    assert "current working directory" in prompt


def test_default_system_prompt_is_builder_output():
    assert DEFAULT_SYSTEM_PROMPT == build_default_system_prompt()
