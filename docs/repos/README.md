# Per-repository pattern documentation

Each modernization target can ship one or more **Markdown** files (paths listed under `pattern_docs` in `data/registry.yaml`).

Suggested sections:

1. **Context** — service boundaries, frameworks, PHP/runtime version targets.
2. **Legacy patterns** — what outdated APIs or styles look like in *this* repo (with short examples).
3. **Target state** — preferred replacements, internal libraries, links to style guides.
4. **Do / Don’t** — sharp rules (“never widen visibility of DB handles”, “no new globals”).
5. **Risky areas** — auth, payments, migrations: extra review or block auto-merge.

The **Governance** agent job (or **`POST /api/governance`**) concatenates these files into the generated checklist (truncated if extremely long). Keep each file focused so agents and humans can scan quickly.
