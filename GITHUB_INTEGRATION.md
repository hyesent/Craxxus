# GitHub integration

Craxxus connects to GitHub through the official `gh` (GitHub CLI) credential flow.
Craxxus does **not** accept, store, print, or place GitHub access tokens in model prompts/tool arguments.

## First-time setup

1. Install GitHub CLI: https://cli.github.com/
2. Restart Craxxus so `gh` is visible on PATH.
3. In Craxxus, ask: **"Connect my GitHub account."**
4. Craxxus invokes `gh auth login` with GitHub's browser-based login flow.
5. Verify with: **"Check my GitHub connection."**

After connection, Craxxus can:

- list repositories
- create repositories
- clone repositories with the existing Git tools
- push and pull with the existing Git tools
- create pull requests
- create issues
- inspect GitHub authentication status
- disconnect GitHub

## Security model

Authentication is handled by GitHub CLI's credential store. Craxxus receives only command results and never receives a personal access token as an input parameter.

Remote/destructive/external GitHub actions remain subject to Craxxus's risk/confirmation policy.

## VS Code
The coding workspace can open completed or in-progress projects in VS Code through the installed `code` CLI. Authentication and repository credentials remain outside the model/tool arguments.
