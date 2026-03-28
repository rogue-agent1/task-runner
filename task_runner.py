#!/usr/bin/env python3
"""task_runner — Define and run task pipelines from YAML/JSON config.

Usage:
    task_runner.py run tasks.json
    task_runner.py run tasks.json --only build
    task_runner.py run tasks.json --skip lint
    task_runner.py list tasks.json
    task_runner.py validate tasks.json
    task_runner.py init > tasks.json
"""

import sys
import os
import json
import time
import subprocess
import argparse
from collections import defaultdict


def load_config(path):
    with open(path) as f:
        return json.load(f)


def resolve_order(tasks):
    """Topological sort based on 'depends' field."""
    graph = defaultdict(set)
    all_tasks = set()
    for name, task in tasks.items():
        all_tasks.add(name)
        for dep in task.get('depends', []):
            graph[name].add(dep)

    visited = set()
    order = []
    temp = set()

    def visit(n):
        if n in temp:
            raise ValueError(f'Circular dependency involving {n}')
        if n in visited:
            return
        temp.add(n)
        for dep in graph.get(n, []):
            if dep not in tasks:
                raise ValueError(f'Task {n} depends on unknown task {dep}')
            visit(dep)
        temp.remove(n)
        visited.add(n)
        order.append(n)

    for name in all_tasks:
        visit(name)
    return order


def run_task(name, task, env=None, dry_run=False):
    cmd = task.get('cmd') or task.get('command')
    if not cmd:
        return True, 0, 'No command'

    cwd = task.get('cwd', '.')
    timeout = task.get('timeout', 300)
    task_env = dict(os.environ)
    if task.get('env'):
        task_env.update(task['env'])
    if env:
        task_env.update(env)

    if dry_run:
        print(f'  [DRY RUN] {name}: {cmd}')
        return True, 0, ''

    print(f'  ▶ {name}: {cmd}')
    start = time.time()
    try:
        result = subprocess.run(
            cmd, shell=True, cwd=cwd, env=task_env,
            capture_output=True, text=True, timeout=timeout
        )
        elapsed = time.time() - start
        if result.returncode != 0:
            print(f'  ✗ {name} failed ({elapsed:.1f}s, exit {result.returncode})')
            if result.stderr:
                for line in result.stderr.strip().split('\n')[:5]:
                    print(f'    {line}')
            return False, elapsed, result.stderr
        else:
            print(f'  ✓ {name} ({elapsed:.1f}s)')
            if result.stdout.strip():
                for line in result.stdout.strip().split('\n')[:3]:
                    print(f'    {line}')
            return True, elapsed, result.stdout
    except subprocess.TimeoutExpired:
        elapsed = time.time() - start
        print(f'  ⏰ {name} timed out ({timeout}s)')
        return False, elapsed, 'timeout'


def cmd_run(args):
    config = load_config(args.config)
    tasks = config if isinstance(config, dict) else {t['name']: t for t in config}

    # Filter
    if args.only:
        only = set(args.only.split(','))
        # Include dependencies
        def add_deps(name):
            only.add(name)
            for dep in tasks.get(name, {}).get('depends', []):
                add_deps(dep)
        for name in list(only):
            add_deps(name)
        tasks = {k: v for k, v in tasks.items() if k in only}
    if args.skip:
        skip = set(args.skip.split(','))
        tasks = {k: v for k, v in tasks.items() if k not in skip}

    try:
        order = resolve_order(tasks)
    except ValueError as e:
        print(f'❌ {e}')
        sys.exit(1)

    print(f'Running {len(order)} tasks...\n')
    results = {}
    total_time = 0
    failed = False

    for name in order:
        task = tasks[name]
        if task.get('condition'):
            # Simple condition: check if env var is set
            cond = task['condition']
            if cond.startswith('$') and not os.environ.get(cond[1:]):
                print(f'  ⊘ {name} skipped (condition: {cond})')
                continue

        ok, elapsed, output = run_task(name, task, dry_run=args.dry_run)
        results[name] = {'ok': ok, 'time': elapsed}
        total_time += elapsed

        if not ok and not task.get('allow_failure', False):
            failed = True
            if not args.force:
                print(f'\n❌ Pipeline failed at {name}')
                break

    # Summary
    passed = sum(1 for r in results.values() if r['ok'])
    failed_count = sum(1 for r in results.values() if not r['ok'])
    print(f'\n{"❌" if failed else "✅"} {passed} passed, {failed_count} failed ({total_time:.1f}s total)')
    sys.exit(1 if failed else 0)


def cmd_list(args):
    config = load_config(args.config)
    tasks = config if isinstance(config, dict) else {t['name']: t for t in config}

    try:
        order = resolve_order(tasks)
    except ValueError as e:
        print(f'Error: {e}')
        sys.exit(1)

    for i, name in enumerate(order, 1):
        task = tasks[name]
        deps = task.get('depends', [])
        cmd = task.get('cmd', task.get('command', ''))
        dep_str = f' (after: {", ".join(deps)})' if deps else ''
        print(f'  {i}. {name}{dep_str}')
        if cmd:
            print(f'     {cmd}')


def cmd_validate(args):
    config = load_config(args.config)
    tasks = config if isinstance(config, dict) else {t['name']: t for t in config}

    errors = []
    for name, task in tasks.items():
        if not task.get('cmd') and not task.get('command'):
            errors.append(f'{name}: missing cmd/command')
        for dep in task.get('depends', []):
            if dep not in tasks:
                errors.append(f'{name}: unknown dependency {dep}')

    try:
        resolve_order(tasks)
    except ValueError as e:
        errors.append(str(e))

    if errors:
        print('❌ Validation errors:')
        for e in errors:
            print(f'  - {e}')
        sys.exit(1)
    else:
        print(f'✅ Valid: {len(tasks)} tasks, no issues')


def cmd_init(args):
    template = {
        "lint": {"cmd": "echo 'linting...'", "depends": []},
        "test": {"cmd": "echo 'testing...'", "depends": ["lint"]},
        "build": {"cmd": "echo 'building...'", "depends": ["test"]},
        "deploy": {"cmd": "echo 'deploying...'", "depends": ["build"], "condition": "$CI"},
    }
    print(json.dumps(template, indent=2))


def main():
    p = argparse.ArgumentParser(description='Task pipeline runner')
    sub = p.add_subparsers(dest='cmd', required=True)

    s = sub.add_parser('run', help='Run task pipeline')
    s.add_argument('config')
    s.add_argument('--only', help='Run only these tasks (comma-separated)')
    s.add_argument('--skip', help='Skip these tasks')
    s.add_argument('--force', action='store_true', help='Continue on failure')
    s.add_argument('--dry-run', action='store_true')
    s.set_defaults(func=cmd_run)

    s = sub.add_parser('list', help='List tasks in execution order')
    s.add_argument('config')
    s.set_defaults(func=cmd_list)

    s = sub.add_parser('validate', help='Validate task config')
    s.add_argument('config')
    s.set_defaults(func=cmd_validate)

    s = sub.add_parser('init', help='Generate template config')
    s.set_defaults(func=cmd_init)

    args = p.parse_args()
    args.func(args)


if __name__ == '__main__':
    main()
