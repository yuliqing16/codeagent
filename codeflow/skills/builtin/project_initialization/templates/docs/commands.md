# Commands & Workflows

## Development Commands

### Installation
```bash
{{ commands.install or "# TODO: add install command" }}
```

### Development Server
```bash
{{ commands.dev or "# TODO: add dev command" }}
```

### Building
```bash
{{ commands.build or "# TODO: add build command" }}
```

### Testing
```bash
{{ commands.test or "# TODO: add test command" }}
```

{% if commands.lint %}
### Code Quality
```bash
{{ commands.lint }}
```
{% endif %}

## Common Tasks

{% if project.type == 'python' %}
### Adding Dependencies
```bash
# Add runtime dependency
{{ package_manager }} add <package>

# Add development dependency
{{ package_manager }} add --dev <package>
```
{% elif project.type == 'nodejs' %}
### Adding Dependencies
```bash
# Add runtime dependency
{{ package_manager }} add <package>

# Add development dependency
{{ package_manager }} add -D <package>
```
{% endif %}

### Running Single Test
```bash
{{ commands.test_single or "# TODO: add single test command" }}
```
