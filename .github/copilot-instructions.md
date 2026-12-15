# Agent Execution Guidelines

## Terminal & Execution Restrictions
- **Do NOT run long-running server processes**: Never execute commands like `streamlit run app.py`, `python -m http.server`, or any background servers.
- **Do NOT launch browsers or attempt GUI testing**: Web UI testing and manual validation will be performed directly by the user.
- **Allowed commands**: You may only inspect files, check syntax, run non-interactive unit tests (e.g., `pytest`), or check imports if explicitly requested.
- **Focus**: Limit your role to code generation, refactoring, and static code verification. Do not start the application yourself.

## Test Execution Rules
- Keep automated unit and regression tests under the repository-root `tests/` directory. Organize them by domain: `tests/chat/`, `tests/coding/`, and `tests/backend/`. Do not create test files in the repository root.
- `pytest.ini` limits automatic collection to `tests/`. Keep `practice/` scripts and archived `legacy/streamlit_ui/tests/` outside current automated runs; do not pull legacy UI tests into the active suite unless a task explicitly targets that archived app.
- Keep tests runnable without external services such as Ollama. Isolate file and database I/O with `tmp_path` or `:memory:`. Keep fixtures function-scoped when they own temporary paths, mutable application state, database state, or monkeypatches; widen fixture scope only for immutable, expensive setup that is demonstrably safe to share.

### Fast Feedback
- During implementation, run the focused commands for each affected domain:
	- Chat: `.\.venv\Scripts\python.exe -m pytest tests/chat -q`
	- Coding mode: `.\.venv\Scripts\python.exe -m pytest tests/coding -q`
	- Backend core, database, or server: `.\.venv\Scripts\python.exe -m pytest tests/backend/core -q`
	- Image studio: `.\.venv\Scripts\python.exe -m pytest tests/backend/image -q`
	- LoRA training or tagging: `.\.venv\Scripts\python.exe -m pytest tests/backend/lora -q`
	- VRAM management: `.\.venv\Scripts\python.exe -m pytest tests/backend/vram -q`
- For visual-only frontend work, do not add UI regression tests. For documentation-only changes, no domain-specific test is required during implementation.

### Final Integration Verification
- Before the final report for every task, run `.\.venv\Scripts\python.exe -m pytest tests/chat tests/coding tests/backend -q` to check cross-domain regressions. Report any failure or blocker explicitly.
- For any frontend change, also run `npm run build` from `frontend/` before the final report.

### Regression Test Criteria
- Add regression tests for business logic or safety-boundary changes, including data-loss prevention, file-sandbox path isolation, AST syntax guards, zero-write prevention, SSE serialization integrity, and API status contracts.
- Do not add regression tests for visual CSS or layout-only bugs. Follow the Test-Skip Rules above instead.

## Frontend Development Guidelines
- **UI semantic naming (`data-ui`)**: When creating or modifying meaningful UI containers or regions, including screens, modals, popovers, side panels, headers, card groups, and major buttons, do not rely on Tailwind CSS classes alone. Add an intuitive `kebab-case` `data-ui="<area-role>"` attribute so the element can be identified immediately in browser DevTools and code searches. Examples: `data-ui="image-gen-panel"`, `data-ui="model-swap-banner"`, and `data-ui="workspace-settings-popover"`.

## Prompt Example Templates
- Maintain a matching `.md.example` template for each system or functional prompt, including prompts under `prompts/tools/`, `prompts/workflow/`, and `prompts/context_summary.md`.
- Exception: under `prompts/persona/`, do not create a separate example for each personalized character persona such as `01_persona_*.md`. Keep only `00_persona_general.md.example` and the representative sample `01_persona_name.md.example`.