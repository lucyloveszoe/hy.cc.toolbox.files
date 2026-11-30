---
name: history-files-merge
description: Load the history-files-merge processing pipeline (PROCESSING_LOGIC.md) before working on zips, saved forum pages, .doc/.txt/.pdf, images or data.done sets. Use when the user asks to process a new batch (inputs/, data/<folder>), de-duplicate, route reports/txt into the library, clean noise, audit data.done, or says "load context" / "processing logic" for history-files-merge.
---

# history-files-merge: load the processing context

The single source of truth is **`history-files-merge/PROCESSING_LOGIC.md`** (project root of this sub-project). This skill does not copy it; it makes sure it is loaded and followed. Do not answer from this summary alone.

## 1. Load (every time this skill runs)

1. Read `PROCESSING_LOGIC.md` **completely**. It is ~380 lines / ~50k tokens, more than one Read returns: read it in pages (`offset`/`limit`, e.g. 1-160, 160-300, 300-end) until the last line (§12). §11 (known gaps / per-batch history) is long; read it anyway — it holds the user's past decisions.
2. Read the project memory if not already in context: `~/.claude/projects/-Users-hany-Documents-cc-self-hy-cc-toolbox-files/memory/` → `history-files-merge-playbook.md` (user decisions, latest state), `feedback-never-delete-outputs.md`, `feedback-git-workflow.md`.
3. Evidence for older runs lives in `history_backup/` (`PROCESSING_RULES.md` = "H§N", `Reports.series_PROCESSING.md` = "R§N"). Open only when a section reference needs it.
4. Tell the user in 3-5 lines what was loaded (doc sections, last recorded state/date) and ask for, or proceed with, their instruction.

## 2. Start-of-session checks (before any step that touches data)

- `git status` / `git log -3` (another Claude session may have edited shared tools on `main`; don't touch files you didn't change).
- Activate the venv first: `source venv/bin/activate`, then Python. Paths come from `hfm_config.py` (`DD` = `~/Downloads/data.done`, `DL`, `SCRATCH`; override via `HFM_*` env vars).
- Re-list the real state (`inputs/`, `~/Downloads/data`, `data.done`) — the user moves/renames/deletes between turns.
- Run `session_tools_2026.11.28/audit_html_links.py` (read-only, expected 0 problems) and compare with the last recorded state.

## 3. Ground rules that must never slip (full list: §0, §7, §12)

- `inputs/` and originals are read-only; one fresh scratch dir per zip (in the session scratchpad / `SCRATCH`).
- Dry run by default, `--go` to act; back up every CSV/page rewritten; inspect one written file after `--go`.
- Look before delete/overwrite; duplicates go to a quarantine with `removed_to_kept.tsv`; delete quarantines/zips only on the user's word after a fresh byte/coverage check. Never `rm -rf` an output folder.
- Never print document bodies (explicit content): counts, titles, short context only.
- String comparison: lowercase + strip whitespace; file names NFC + lower case (APFS is case-insensitive). Numbers rounded to 2 decimals. `LC_ALL=C` for `sort`/`uniq` on CJK paths.
- Finished set layout: `data.done/<set>_<date>/{html,images,txt}` (§8); no CSVs in finished sets except `mc_2026.11.19`.
- De-dup library-wide; a superset copy replaces the library copy in place; "same text, different image bytes" is held for the user.
- Report honestly: counts before/after, skipped, unresolved. Ask only on a real choice; when the rules decide, state the default and proceed.
- Git: one step per request (branch → ff-merge main → delete branch → push), only when asked.

## 4. After the work

Every new or changed script goes into the §9 script map (name, folder, arguments as the script accepts them). Record new rules, adapters, tools and user decisions in `PROCESSING_LOGIC.md` (right section + a dated bullet in §11), not in `history_backup/`, and update the playbook memory with the session's decisions and end state. This skill lives in `.claude/skills/history-files-merge/SKILL.md` (loaded by Claude Code) with an identical copy in `skills/history-files-merge/SKILL.md`: edit one, copy it over the other.
