# Craxxus VS Code integration

Craxxus integrates with VS Code through the official `code` command-line interface.

## Tools
- `vscode_status` — verify CLI availability/version
- `vscode_open` — open a folder/path
- `vscode_open_file` — open a file, optionally at a line/column
- `vscode_extensions` — list installed extensions

## Design
VS Code is the human-facing editor/workspace. Craxxus remains capable of inspecting,
editing, building, testing, committing, and pushing projects without VS Code being open.
No VS Code credentials are accepted by these tools.
