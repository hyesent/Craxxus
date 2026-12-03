"""Canned answer for 'what can you do?' — deterministic, always complete."""

CAPABILITIES_ANSWER = """A lot. Grouped by what it does for you:

FILES & SEARCH
Read, write, edit, move, rename, delete any file or folder. List directories,
walk trees. Find files by name. Search inside files with regex. Diff two files.
Delete goes to a recoverable trash bin first.

SHELL, CODE & SCRIPTS
Run any shell command. Run short Python snippets for math, parsing, checks.
Run full Python scripts that produce files, charts, images, CSVs.
Inspect entire project folders, search codebases, inspect dependencies, syntax-check projects, run test suites, format and lint code, explain code, generate tests, analyze failures, review code with the coding specialist, create backups, apply precise single- or multi-file patches, and roll back failed edits.

AGENT PLANS
For substantial tasks, Craxxus creates a persistent step-by-step mission. Only the tool needed for the current step is exposed, the result is observed, and the plan can change before the next step. Coding work calls the specialist coder only when the plan reaches an actual code-analysis or code-editing step.


SOFTWARE PROJECT WORKSPACES
Build and modify real project folders, not just snippets. Inspect the whole project first, identify the stack and dependencies, make a bounded plan, implement across files, run syntax/build/tests, repair failures, verify the result, and package the finished folder or ZIP. Small requests such as adding one function can stay as a single-tool operation; larger website/app requests can use the full plan → build → test → repair → verify → package workflow.

WEB
Search the web. Fetch a single page. Crawl a site a few pages deep. Make raw
HTTP requests with any method, headers, or body.

IMAGES, SVG & VISION
Create SVGs — logos, icons, diagrams, charts — from a spec and render them to
PNG. Preview in the browser. Resize, crop, rotate, and annotate images. Compose
real image assets into canvases with layers, backgrounds, precise coordinates,
text, shapes, opacity, and fit/fill placement. Validate and compare images,
convert PNG/JPEG/WEBP/TIFF, and produce final artifacts. Take screenshots of
the screen or a region. Read text from any image with OCR. Detect objects in an image.

DOCUMENTS & DATA
Extract text from PDFs, Word docs, and Excel files. Summarize and query CSVs.
Create PDFs from text or markdown. Merge PDFs. Extract specific pages. Convert
markdown to HTML. Query JSON and SQLite databases.

ARCHIVES
Create, list, and extract zip and tar archives.

GIT & GITHUB
Any git command: status, log, diff, add, commit, branch, merge, push, pull,
clone, stash, reset, reflog, blame, remotes. 

SYSTEM CONTROL
List running processes with CPU and memory. Kill a process. Find what's using
a port. Read network interfaces and active connections. List and control
Windows services. Read and set environment variables. Show what runs on boot.
Show disk usage per folder.

BUILD & PACKAGE
Run .sh, .ps1, and .bat scripts. Install, list, and freeze Python packages.
Start and stop a local HTTP server on any folder.

DOCKER
List containers and images. Start and stop containers. View logs.


SCHEDULES
Set timers — "remind me in 10 minutes to X". Watch a folder and trigger an
action when files appear. Read and write .ics calendar files.

MEMORY & FACTS
Remember facts about you across all chats — name, preferences, projects,
people, goals. Index files for semantic search and recall them later.

MACROS
Save and replay named sequences of actions.

SOCIAL / OSINT
Reverse image search a picture across Yandex, Google, and TinEye — find where
else it appears. Read a public social profile (name, bio, work, education,
location). Cross-reference several profiles and flag inconsistencies. Extract
Facebook profile ID from an image filename. Run a scam-signal checklist.

AND BEYOND THE TOOLS
A dashboard with pages for chat history, runs, projects, artifacts, research,
files, memory, tools, activity, and settings. Per-chat and cross-chat memory.
Search across all your chats. Backup and restore the whole state. Export
individual chats.

What would you like to try?"""