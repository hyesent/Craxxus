# Capability + Coding Workspace Integration

This build integrates the software-project capability into the main Craxxus build.

## Project behavior

- Project/website/app requests route to `code_project`.
- The project workflow can inspect a real folder, identify dependencies, plan bounded work, implement files, run checks/tests, repair failures, verify, and package the folder.
- Small operations remain narrow: a request such as image resizing routes only to the image resize operation.
- Git operations are real subprocess-backed Git commands exposed individually; Git is not a fake/mock layer.

## Integrated capability contract

See `CAPABILITY_MANIFEST.md` and `capability_manifest.py`.

## Verification

The integrated source build passes the complete test suite (109/109 after the hardening pass).
A separate smoke test also created a temporary Git repository, staged a file, committed it, created a branch, and read the resulting Git history successfully.


## VS Code workspace integration
Craxxus uses the installed `code` CLI as a human-facing workspace bridge. It can check VS Code availability, open project folders, open files at line/column locations, and list installed extensions. VS Code is not required for Craxxus to perform project inspection, editing, builds, tests, Git, or GitHub operations.
