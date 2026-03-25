# Architecture

## Overview
{{ architecture.overview or project.description }}

## Directory Structure

```
{{ directory_tree }}
```

## Core Modules

{% for module in architecture.core_modules %}
### {{ module.name }}
{{ module.description }}
- **Path**: `{{ module.path }}`
- **Key Files**: {{ module.files | join(', ') }}

{% endfor %}

{% if architecture.entry_points %}
## Entry Points

{% for entry in architecture.entry_points %}
- `{{ entry.path }}` - {{ entry.description }}
{% endfor %}
{% endif %}

{% if architecture.data_flow %}
## Data Flow
{{ architecture.data_flow }}
{% endif %}

## Dependencies

{% if project.dependencies %}
### Production
{% for dep in project.dependencies %}
- {{ dep }}
{% endfor %}
{% endif %}

{% if project.dev_dependencies %}
### Development
{% for dep in project.dev_dependencies %}
- {{ dep }}
{% endfor %}
{% endif %}
