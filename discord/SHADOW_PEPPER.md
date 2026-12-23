# Shadow Pepper Siege server

The `shadow-pepper.mjs` module is isolated to guild `1481877784413606041`. Existing Shadow Syndicate maintenance and commands keep their original guild guard. Discord signatures are verified before either server's interactions are dispatched.

## Member controls

The roles channel uses compact category buttons and an eight-tier Siege rank picker. Each category opens privately with the member's current choices selected. The configured role IDs must be unmanaged roles with no server-level permissions and below the bot's highest role. A selection changes only the invoking member's roles in that group. All 36 rank divisions belong to one single-choice group, so changing tiers also removes the old rank.

The expanded handler accepts `pepper:role:<action>:<group>` IDs and remains compatible with the original `pepper:roles:<group>` selectors. Groups may define `labels`, `description`, `button_label`, and `tiers`. Optional `aliases` map visible choices to original role IDs; shared Console aliases remain held when switching between PlayStation and Xbox. `alias_labels` explain old badges whose platform cannot be inferred. Alias roles receive the same permission, hierarchy, and overlap checks as visible roles. A per-member/category D1 lease serializes simultaneous selections.

Restore choices from the archived role messages, reusing existing IDs and preserving current assignments. Do not turn staff roles or earned activity rewards into public self-service choices merely because their server permissions are zero.

The stats panel offers **Set up my profile**, **My profile**, and **Stats help**. A native form saves platform and exact player name for that member in Shadow Peppers. The private profile card has a platform-specific R6 Tracker shortcut, editing, and removal controls. Saving is not game-account verification or linking to Stat Tracker. For stats inside Discord, members still use the official Tracker Network Stat Tracker app's `/r6` command. Syndicate Hub does not scrape stats or invoke another app's commands.

The three squad channels offer **Create squad** and **My squad**. A native form collects platform, region, open spots, rank preference, and optional notes, then publishes a consistent card. Members use **Join squad** and **Leave squad**; the host or authorized staff can close the card. Ranked/casual squads have five seats and customs ten. The open-spots choice accounts for teammates already with the host.

Squads persist in D1 with one active post per host, atomic capacity checks, message-publication recovery, and rendering leases. Listings expire after two hours. The maintenance schedule refreshes expired or dirty cards, backs off Discord failures, and does not recreate messages deleted by moderators. User notes and role confirmations cannot trigger incidental pings.

## Applying a layout

The Shadow Peppers schedule is `*/1 * * * *`; it has its own invocation and Discord request budget. Keep the existing `* * * * *` and `0-59 * * * *` schedules unchanged. While setup is enabled, this invocation runs setup jobs only. Once setup is disabled, it maintains squad cards. **Keep this schedule after setup** so listings expire visibly without another member click.

The first invocation stores a read-only original inventory in D1, then idles with `enabled=0`. Inventory includes channels, roles, guild settings, and the bot's membership, not a member directory. Keep private inventories and generated plans outside this public repository.

Use `node discord/tools/plan-shadow-pepper.mjs <private-inventory.json> <private-plan.json>` to prepare a plan. Inspect live moderation restrictions and staff posting permissions before enabling it. Preserve private channel overwrites. Reuse suitable public conversation channels; archive obsolete public history instead of deleting it.

D1 tables:

- `shadow_pepper_config`: migration enable flag, inventory request flag, and member role-menu configuration.
- `shadow_pepper_inventory`: immutable `original` and refreshed `latest` snapshots.
- `shadow_pepper_refs`: stable channel, role, and message IDs by key.
- `shadow_pepper_jobs`: ordered JSON operations, leases, results, and retry/error details.
- `shadow_pepper_role_locks`: short-lived locks for member/category changes.
- `shadow_pepper_stats_profiles`: each member's saved profile shortcut, with a removal control.
- `shadow_pepper_squads` and `shadow_pepper_squad_members`: persistent squad state and roster.

Seed known references and explicit reviewed jobs, then set `enabled=1`. Jobs use `$ref:key` substitutions and must target the fixed guild or ownership-checked channels. There is no public administration endpoint, and migration jobs do not delete channels, roles, or messages. New channel, role, and panel creation checks for prior successes before retrying.

After creation, resolve the role-menu template against the actual reference IDs and store it in `role_config`. Request a final inventory, verify permissions and bot-owned panels, and set `enabled=0`. Keep the Shadow Peppers schedule for squad maintenance. Role and profile controls respond directly to signed interactions.

## Checks

Run `node discord/test-shadow-pepper.mjs` and the Shadow Peppers, community, panel, and cron-isolation tests. The focused tests cover competing joins, lost posting receipts, expiry, role aliases and hierarchy, rank replacement, saved-profile ownership, and restart-safe controls. Confirm deployed module hashes match the repository and all unrelated modules are unchanged. Preserve all existing Worker exports, bindings, secrets and schedules on upload. Never announce bot-only changes as Storage Hunters script releases.
