# Style Guide

## Code Conventions

{% if style.formatter %}
### Formatting
- **Tool**: {{ style.formatter }}
- **Command**: `{{ commands.format }}`
{% endif %}

{% if style.linter %}
### Linting
- **Tool**: {{ style.linter }}
- **Command**: `{{ commands.lint }}`
{% endif %}

{% if style.conventions %}
### Naming Conventions
{% for convention in style.conventions %}
- {{ convention }}
{% endfor %}
{% endif %}

## Pre-commit Hooks

{% if style.pre_commit %}
This project uses pre-commit hooks. Install with:
```bash
pre-commit install
```

Hooks configured:
{% for hook in style.pre_commit_hooks %}
- {{ hook }}
{% endfor %}
{% else %}
No pre-commit hooks configured.
{% endif %}

## Type Checking

{% if style.type_checker %}
- **Tool**: {{ style.type_checker }}
- **Command**: `{{ commands.type_check }}`
{% endif %}
