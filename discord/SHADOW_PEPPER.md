# Shadow Pepper Siege server

The `shadow-pepper.mjs` module is isolated to guild `1481877784413606041`. Existing Shadow Syndicate maintenance and commands keep their original guild guard. Discord signatures are verified before either server's interactions are dispatched.

## Member controls

The roles channel uses compact category buttons and an eight-tier Siege rank picker. Each category opens privately with the member's current choices selected. The configured role IDs must be unmanaged roles with no server-level permissions and below the bot's highest role. A selection changes only the invoking member's roles in that group. All 36 rank divisions belong to one single-choice group, so changing tiers also removes the old rank.

The expanded handler accepts `pepper:role:<action>:<group>` IDs and remains compatible with the original `pepper:roles:<group>` selectors. Groups may define `labels`, `description`, `button_label`, and `tiers`. Optional `aliases` map visible choices to original role IDs; shared Console aliases remain held when switching between PlayStation and Xbox. `alias_labels` explain old badges whose platform cannot be inferred. Alias roles receive the same permission, hierarchy, and overlap checks as visible roles. A per-member/category D1 lease serializes simultaneous selections.

Restore choices from the archived role messages, reusing existing IDs and preserving current assignments. Do not turn staff roles or earned activity rewards into public self-service choices merely because their server permissions are zero.

The retired stats panel offered **Set up my profile**, **My profile**, and **Stats help**. A native form saves platform and exact player name for that member in Shadow Peppers. The private profile card has a platform-specific R6 Tracker shortcut, editing, and removal controls. Saving is not game-account verification or linking to Stat Tracker. The saved profile interaction remains supported for compatibility, but the stats channel has been removed. No stats are fetched by this bot. Syndicate Hub does not scrape stats or invoke another app's commands.

The surviving `🎯・find-a-squad` text channel (formerly ranked-lfg) offers **Create squad** and **My squad**. A native form collects platform, region, open spots, rank preference, and optional notes, then publishes a consistent card. Members use **Join squad** and **Leave squad**; the host or authorized staff can close the card, which deletes the listing message. Failed deletes retry through the same one-shot alarm. Ranked squads have five seats. Members meet in the existing 🔊 Lobby voice channel. The retired casual/customs channels and dedicated ranked voice rooms are no longer referenced by the live finder. The open-spots choice accounts for teammates already with the host.

Squads persist in D1 with one active post per host, atomic capacity checks, message-publication recovery, and rendering leases. Listings expire after two hours. A separate named Durable Object in the existing binding uses one-shot alarms for active listings and failed card edits. It refreshes expired or dirty cards, backs off Discord failures, and does not recreate messages deleted by moderators. After there is no work due, no alarm remains scheduled. Expired or closed cards that stay inaccessible beyond their expiration plus 15 minutes are left alone until a member interacts. User notes and role confirmations cannot trigger incidental pings.

## Applying a layout

The Shadow Peppers layout trigger `*/1 * * * *` is disabled during normal operation. It can be temporarily restored for an explicitly requested layout change, then removed when the queued work is complete. Keep the existing `* * * * *` and `0-59 * * * *` schedules unchanged. The completed emoji transfer and letter cleanup are no longer called on ordinary cron ticks. The squad alarm, role controls, and profile controls respond to member activity. No Shadow Peppers polling runs while the server is idle.

The first invocation stores a read-only original inventory in D1, then idles with `enabled=0`. Inventory includes channels, roles, guild settings, and the bot's membership, not a member directory. Keep private inventories and generated plans outside this public repository.

The original full-server migration planner is retained for historical/recovery purposes. Do not rerun that legacy layout for the current simplified server because it includes deleted channels. Use explicit reviewed jobs to make narrow changes to the current live inventory. Inspect live moderation restrictions and staff posting permissions before enabling it. Preserve private channel overwrites. Reuse suitable public conversation channels; archive obsolete public history instead of deleting it.

D1 tables:

- `shadow_pepper_config`: migration enable flag, inventory request flag, and member role-menu configuration.
- `shadow_pepper_inventory`: immutable `original` and refreshed `latest` snapshots.
- `shadow_pepper_refs`: stable channel, role, and message IDs by key.
- `shadow_pepper_jobs`: ordered JSON operations, leases, results, and retry/error details.
- `shadow_pepper_role_locks`: short-lived locks for member/category changes.
- `shadow_pepper_stats_profiles`: each member's saved profile shortcut, with a removal control.
- `shadow_pepper_squads` and `shadow_pepper_squad_members`: persistent squad state and roster.

Seed known references and explicit reviewed jobs, then set `enabled=1`. Jobs use `$ref:key` substitutions and must target the fixed guild or ownership-checked channels. There is no public administration endpoint, and migration jobs do not delete channels, roles, or messages. New channel, role, and panel creation checks for prior successes before retrying.

After creation, resolve the role-menu template against the actual reference IDs and store it in `role_config`. Request a final inventory, verify permissions and bot-owned panels, set `enabled=0`, and remove the temporary setup trigger. The one-shot alarm handles ongoing squad expiry. Role and profile controls respond directly to signed interactions.

## Checks

Run `node discord/test-shadow-pepper.mjs` and the Shadow Peppers, community, panel, and cron-isolation tests. The focused tests cover competing joins, lost posting receipts, expiry, role aliases and hierarchy, rank replacement, saved-profile ownership, and restart-safe controls. Confirm deployed module hashes match the repository and all unrelated modules are unchanged. Preserve all existing Worker exports, bindings and secrets on upload, and preserve the unrelated schedules. Never announce bot-only changes as Storage Hunters script releases.
