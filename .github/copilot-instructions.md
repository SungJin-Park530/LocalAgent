# Agent Execution Guidelines

## Terminal & Execution Restrictions
- **Do NOT run long-running server processes**: Never execute commands like `streamlit run app.py`, `python -m http.server`, or any background servers.
- **Do NOT launch browsers or attempt GUI testing**: Web UI testing and manual validation will be performed directly by the user.
- **Allowed commands**: You may only inspect files, check syntax, run non-interactive unit tests (e.g., `pytest`), or check imports if explicitly requested.
- **Focus**: Limit your role to code generation, refactoring, and static code verification. Do not start the application yourself.

## Execution & Search Efficiency
- **Avoid unnecessary loops**: Complete all requested code edits first before running verification commands. Do not run tests or builds after every small patch.
- **Stop when a target is missing**: If an explicitly referenced symbol, module, or file (e.g., `TEV`) is not found after one targeted search, stop and report/ask instead of inventing a custom replacement.
- **Stay strictly in scope**: Do not enter self-directed edge-case refinement loops beyond what the user explicitly requested.

## Test Execution Rules (Diet Policy)
- Keep automated tests under the repository-root `tests/` directory (`tests/chat/`, `tests/coding/`, `tests/backend/`). Do not create test files in the repository root.
- `pytest.ini` limits automatic collection to `tests/`. Keep `practice/` scripts and archived `legacy/streamlit_ui/tests/` outside automated runs unless explicitly targeted.
- Keep tests runnable without external services such as Ollama. Isolate file and database I/O with `tmp_path` or `:memory:`.

### Focused Verification (Default)
- Run **ONLY** the directly affected test file(s) **once** after all code edits are complete:
  - Example: `.\.venv\Scripts\python.exe -m pytest tests/chat/test_workspace_tools.py -q`
- **Do NOT run the full suite (`tests/chat tests/coding tests/backend`) automatically.** Full integration tests are executed manually by the user when needed.
- For frontend changes, run `npm run build` from `frontend/` **once** at the end. Do not run `npm run test` unless explicitly requested.
- For visual-only frontend work or documentation-only changes, skip tests entirely.

### When to Write or Update Tests (Selective Policy)
- **Skip** writing tests that merely verify "the feature works as expected" on normal happy paths, simple CRUD, or minor UI wiring.
- **Write/update tests ONLY** for tricky conditional boundaries or critical safety invariants:
  - Context/token limits, truncation, or compression thresholds (e.g., 10K+ token boundaries)
  - Data-loss prevention, file-sandbox path isolation, and zero-write prevention
  - AST syntax guards, SSE serialization integrity, or breaking API status contracts
- Do not add regression tests for visual CSS, layout, or styling bugs.

## Frontend Development Guidelines
- **UI semantic naming (`data-ui`)**: When creating or modifying meaningful UI containers or regions, including screens, modals, popovers, side panels, headers, card groups, and major buttons, do not rely on Tailwind CSS classes alone. Add an intuitive `kebab-case` `data-ui="<area-role>"` attribute so the element can be identified immediately in browser DevTools and code searches. Examples: `data-ui="image-gen-panel"`, `data-ui="model-swap-banner"`, and `data-ui="workspace-settings-popover"`.

## Prompt Example Templates
- Maintain a matching `.md.example` template for each system or functional prompt, including prompts under `prompts/tools/`, `prompts/workflow/`, and `prompts/context_summary.md`.
- Exception: under `prompts/persona/`, do not create a separate example for each personalized character persona such as `01_persona_*.md`. Keep only `00_persona_general.md.example` and the representative sample `01_persona_name.md.example`.