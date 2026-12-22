# Shadow Pepper Siege server

The `shadow-pepper.mjs` module is isolated to guild `1481877784413606041`. Existing Shadow Syndicate maintenance and commands keep their original guild guard. Discord signatures are verified before either server's interactions are dispatched.

## Member controls

Platform, region, and playstyle menus use `pepper:roles:<group>` component IDs. The configured role IDs must be unmanaged roles with no server-level permissions. A selection changes only the invoking member's roles in that group. The roles are intentionally separate from existing staff, access, and moderation roles.

The stats panel links to R6 Tracker and explains the official Tracker Network Stat Tracker app's `/r6` command. Syndicate Hub does not scrape stats or claim to provide an undocumented Tracker API. Stat Tracker is installed separately by a server manager.

## Applying a layout

The temporary setup schedule is `*/1 * * * *`; it has its own invocation and Discord request budget. Keep the existing `* * * * *` and `0-59 * * * *` schedules unchanged. Remove only the temporary setup schedule when the migration and readback are complete.

The first invocation stores a read-only original inventory in D1, then idles with `enabled=0`. Inventory includes channels, roles, guild settings, and the bot's membership, not a member directory. Keep private inventories and generated plans outside this public repository.

Use `node discord/tools/plan-shadow-pepper.mjs <private-inventory.json> <private-plan.json>` to prepare a plan. Inspect live moderation restrictions and staff posting permissions before enabling it. Preserve private channel overwrites. Reuse suitable public conversation channels; archive obsolete public history instead of deleting it.

D1 tables:

- `shadow_pepper_config`: migration enable flag, inventory request flag, and member role-menu configuration.
- `shadow_pepper_inventory`: immutable `original` and refreshed `latest` snapshots.
- `shadow_pepper_refs`: stable channel, role, and message IDs by key.
- `shadow_pepper_jobs`: ordered JSON operations, leases, results, and retry/error details.

Seed known references and explicit reviewed jobs, then set `enabled=1`. Jobs use `$ref:key` substitutions and must target the fixed guild or ownership-checked channels. There is no public administration endpoint, and migration jobs do not delete channels, roles, or messages. New channel, role, and panel creation checks for prior successes before retrying.

After creation, resolve the role-menu template against the actual reference IDs and store it in `role_config`. Request a final inventory, verify permissions and bot-owned panels, set `enabled=0`, and remove the temporary cron. Role menus continue working without that cron.

## Checks

Run the migration and plan tests along with existing community, panel, and cron-isolation tests. Confirm deployed module Git hashes match the repository and all unrelated modules are unchanged. Never announce bot-only changes as Storage Hunters script releases.
