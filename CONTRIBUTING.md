# Contributing to output-guard

> **Early stage project** — output-guard is pre-v0.1. We welcome issues and
> discussions, but PR review cycles are not guaranteed until the core API
> stabilizes.

Thank you for your interest in contributing!

## Getting Started

### Prerequisites

- Python >= 3.10
- [pip](https://pip.pypa.io/) (or your preferred package manager)

### Setup

```bash
# Clone the repository
git clone https://github.com/xinqianz/output-guard-oss.git
cd output-guard

# Create a virtual environment
python -m venv .venv
source .venv/bin/activate  # Linux/macOS
# .venv\Scripts\activate   # Windows

# Install in development mode (once pyproject.toml is available)
pip install -e ".[dev]"
```

## Development Workflow

### Running Tests

```bash
pytest
```

### Linting

```bash
ruff check .
ruff format --check .
```

### Making Changes

1. Fork the repository and create a feature branch from `main`.
2. Make your changes, keeping commits focused and well-described.
3. Add or update tests for any new functionality.
4. Ensure `pytest` and `ruff check` pass locally.
5. Open a pull request against `main`.

## Pull Request Guidelines

- Keep PRs focused on a single concern.
- Reference any related issues in the PR description.
- Ensure all CI checks pass before requesting review.

## License

By contributing, you agree that your contributions will be licensed under the
[MIT License](LICENSE).
