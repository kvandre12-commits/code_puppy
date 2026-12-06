# Artifact Retention

Code Puppy retains durable project knowledge, not every artifact produced while
work happens. Screenshots, logs, APK staging copies, and generated previews are
evidence inputs. They are not canonical project memory.

## Core rule

```text
raw evidence -> bounded quarantine -> structured finding -> durable artifact
```

A future session should continue from contracts, commits, tests, decisions, and
work items. It should not need a screenshot or full terminal transcript to
reconstruct what happened.

## Ownership classes

### User-owned

Examples: screenshots, photos, documents, downloads the user created.

- Never delete or modify automatically.
- Inspection requires explicit scope from the user.
- Creating a derivative does not transfer ownership of the original.

### Puppy-created ephemeral

Examples: contact sheets, thumbnails, extracted frames, temporary serving copies.

- Must live under an approved temporary root.
- Must be listed explicitly in a cleanup manifest.
- Cleanup must be announced before execution.
- Cleanup produces a receipt.
- Originals remain untouched and are verified when practical.

### Reproducible build artifacts

Examples: APK staging copies, generated previews, CI logs.

- Keep the latest verified artifact and one known-good rollback when useful.
- Prefer hashes, build IDs, and short failure excerpts over complete logs.
- Temporary transport copies expire after delivery or when the task pauses.

### Project evidence

Examples: test receipts, selected sanitized golden screenshots, benchmark results.

- Retain through the milestone they support.
- Promote only when expensive to reproduce or required for audit.
- User approval is required before a private screenshot becomes durable evidence.

### Durable project knowledge

Examples: contracts, decisions, runbooks, commit references, work-item state.

- Version and retain.
- Archive or remedy deliberately; never delete merely because it is old.
- Follow `KENNEL_DISTILLATION.md` for promotion into institutional memory.

### Audit records

Examples: SharpEdge approval decisions, journals, trade evidence.

- Append-only by default.
- Retention follows the owning project's audit and legal needs.
- Convenience cleanup must never erase authority history.

### Secrets

Examples: tokens, credentials, private headers, identity documents.

- Do not capture in screenshots, logs, manifests, or receipts.
- Redact immediately and rotate when exposure is possible.

## Screenshot audits

A visual audit follows this lifecycle:

1. The user explicitly scopes the folder, count, or files.
2. Puppy selects only that bounded set.
3. Any derivative is created under a temporary root.
4. The visual tool analyzes the selected evidence.
5. Findings are distilled into structured text, code, tests, and commit references.
6. Puppy announces derivative cleanup.
7. Only listed Puppy-created derivatives are removed.
8. Original user files are verified untouched when practical.

Screenshots are never runtime state or authority. SharpEdge surfaces consume
structured contracts such as `signal.json` and operator packets, not pixels.

## Terminal and log policy on Droid

Termux is a constrained interactive renderer. Large output can corrupt the UI or
crash clipboard selection.

- Do not stream long-running watch output into the TUI.
- Spill verbose output to a file.
- Show bounded summaries and short tails.
- Preserve run ID, commit, conclusion, artifact hash, and relevant failure lines.
- Do not render wide contact sheets inline.
- Keep copyable summaries plain-text and small.

## Cleanup manifest

The cleanup helper accepts a JSON document:

```json
{
  "version": 1,
  "artifacts": [
    {
      "path": "/absolute/path/to/temporary-file",
      "owner": "puppy-created",
      "class": "ephemeral-derivative",
      "cleanup_approved": true,
      "reason": "Visual audit complete"
    }
  ]
}
```

The helper is dry-run by default. Apply mode requires:

- an approved root;
- an explicit file path, never a glob;
- `owner` equal to `puppy-created`;
- an ephemeral class;
- `cleanup_approved` equal to true;
- a receipt path;
- a regular, untracked file.

It refuses directories, symlinks, files outside approved roots, Git-tracked
files, unknown ownership, and missing approval.

## Multiple puppies

Agent handoffs carry:

- project and objective;
- bounded work item;
- canonical artifact references;
- commit/test receipts;
- concise findings.

Raw screenshots, raw transcripts, and full logs are not copied between agents by
default.

## Startup

Puppy startup reads a small structured readiness snapshot. It does not replay
screenshots, transcripts, or tool output. Infrastructure may wake automatically;
model inference remains operator-initiated.
