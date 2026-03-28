# task_runner

Define and run task pipelines from JSON config with dependency resolution and conditions.

## Usage

```bash
# Generate template
python3 task_runner.py init > tasks.json

# Run all tasks
python3 task_runner.py run tasks.json

# Run specific task (includes dependencies)
python3 task_runner.py run tasks.json --only build

# Skip tasks
python3 task_runner.py run tasks.json --skip deploy

# Dry run
python3 task_runner.py run tasks.json --dry-run

# List execution order
python3 task_runner.py list tasks.json

# Validate config
python3 task_runner.py validate tasks.json
```

## Features
- Dependency-based execution order (topological sort)
- Circular dependency detection
- Conditional execution (`$ENV_VAR`)
- Timeouts, allow_failure, custom env/cwd
- Force continue on failure

## Zero dependencies. Single file. Python 3.8+.
