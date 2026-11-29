# Syndicate Hub release procedure

Every published update to `StorageHunters` must increment the displayed hub version and receive a short release announcement from the Syndicate Hub bot in `📜・script-updates` (channel `1576468830811848865`). This is part of release completion, not optional.

1. Read and preserve the existing script; record the prior version.
2. Commit the new version with a concise `Release: ...` line describing the user-visible fix or feature.
3. Verify the new script version and commit on main.
4. Check the Discord worker's `script_release_feed` table in the existing Cloudflare D1 database (`4ae648c9-a16f-4669-9e66-b19e646ad166`) for the new version. If the automatic GitHub workflow has not inserted a row, use the authorized Cloudflare connector to insert it idempotently: `INSERT OR IGNORE INTO script_release_feed(version,previous,summary,commit_sha,created_at) VALUES(?,?,?,?,?)`, binding the verified version, prior version, brief summary, actual commit SHA and current ISO timestamp. Do not include keys, tokens, or private code in the summary.
5. The existing bot scheduler posts the embed. Verify the row has a non-null `message_id` before reporting the announcement as delivered. Do not post a duplicate or mark a release delivered based solely on the GitHub commit. If verification is unavailable, clearly report the pending state.

Keep announcements simple: title `Syndicate Hub • vOLD → vNEW`, description one short sentence about changes. Do not announce bot-only or documentation-only edits as script releases.

Preserve unrelated script features and existing Discord configuration.
