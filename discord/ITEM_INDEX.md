# Storage Hunters item index

The bot mirrors the collections on [Storage Hunters Wiki — Items](https://storagehunters.fandom.com/wiki/Items) as complete, scrollable native Discord picture cards. The source currently uses item cards containing a name, rarity color, image and price or drop chance. It is not a conventional item-price table. Preserve the wiki's card order: it follows the collection book, rather than a price sort.

## Source and attribution

Fetch the public MediaWiki API:

```text
https://storagehunters.fandom.com/api.php?action=parse&page=Items&prop=text%7Csections%7Ctemplates%7Crevid&format=json
```

The API's rendered HTML expands the current `Module:ItemData/*` modules, applies index exclusions, and exposes real image URLs in lazy-loaded `data-src` attributes. Fetch the rendered page every hourly refresh even if the `Items` revision is unchanged: an underlying item-data module can change independently. Do not execute wiki Lua or JavaScript.

Source attribution: **Storage Hunters Wiki contributors (Fandom), CC-BY-SA**. The site's `action=query&meta=siteinfo&siprop=rightsinfo&format=json&formatversion=2` response identifies `CC-BY-SA` and links to [Fandom licensing](https://www.fandom.com/licensing). Link back to the Items page and each area's heading. The [page history](https://storagehunters.fandom.com/wiki/Items?action=history) records contributors. Individual image rights can differ; keep their source/item links. Data is reformatted for Discord, not presented as official game data.

## Parsed schema

`parseWikiResponse(payload, { fetchedAt })` accepts the API object or its JSON text. It returns:

- Catalog: `schemaVersion`, `sourceURL`, `revision`, `fetchedAt`, `sections`, `totalItems`, `totalSections`, `sourceGridCount`, `supplementalTables`.
- Section: `id` (wiki heading anchor), `name`, `group` (parent H2 label), `sourceURL`, `columns` (the wiki's 3/4/5-column setting), `items`.
- Item: `name`, `value` (display text), `rarity` (lowercase), `imageURL` or `null`, `itemURL` or `null`, `sortPrice` (numeric cash value when available, otherwise `null`).
- Supplemental table: `id`, `name`, `group`, `sourceURL`, `rows` (text cells, preserving header and row order).

`value` must remain text. Market cards contain percentages, while ordinary cards contain cash values. An unknown value is not zero. Missing images remain placeholders, with their item records retained. Item links are restricted to this wiki; image URLs are restricted to its HTTPS Fandom image CDN path.

The rendered grids intentionally exclude items marked `excludeFromIndex` by the wiki. Importing every row from the raw item-data modules would therefore produce incorrect collection lists. Limited-event and market grids are included because they remain on the requested page. The catalogue does not imply those events are currently active.

As verified on 2026-12-20, Items revision **11430** contained **35 grids and 1,568 card entries** (some items appear in more than one source), grouped as:

| Wiki group | Grids |
| --- | ---: |
| Area Items | 12 |
| Limited Items | 8 |
| Special Item Sources | 14 |
| Admin Event Items | 1 |

Seven cards lacked an image. The supplementary Lost 2 Rewards table is also preserved. Counts are observations of that snapshot, not hard-coded rendering limits.

## Refresh validation

Call `catalogValidationError(candidate, previous)` before persisting a refresh. A non-null result means retain the last good snapshot and record/report the failure, instead of replacing a working index with partial data.

The validator rejects fewer than 12 populated grids or 500 items, mismatched grid/item totals, missing names and malformed records. Section IDs longer than 70 characters or containing a colon are rejected because Discord navigation cannot represent them in the current control format. When a previous snapshot exists, it also rejects a disappearing section or a section losing more than 20% of its items. A legitimate large reorganization needs review; ordinary edits and additions update automatically. Parser errors, malformed API responses, rate limits and fetch failures likewise leave the saved catalogue available.

The parser exports `WIKI_API`, `WIKI_PAGE`, `parseWikiResponse`, `parseItemGridHTML`, `catalogValidationError`, and `decodeWikiText`. It requires no third-party packages or browser DOM.

## Verification

Run `node --test discord/test/wiki-parser.test.mjs` from the repository root. The 11 KB fixture is an authentic, intentionally incomplete excerpt of API revision 11430; it covers ordinary cards, rarity styling, different column counts, market percentages, missing images and the rewards table. Tests also exercise malformed/truncated input, unsafe source URLs, entity decoding, and retention after suspicious reductions. The complete live source was separately parsed to verify all 35 grids and 1,568 entries.


## Native Discord browsing

The public channel contains one compact landing panel with four grouped dropdowns: regular areas, special sources, limited events/markets and admin events. Each menu has a unique interaction ID. Selecting a collection returns a small private response with one native **Open full collection** link. Normal selections use the initial Discord callback and the saved manifest, avoiding an extra webhook request or full collection read. Slow reads retain a bounded deferred fallback.

Each collection has one read-only thread with a native embed for every item: its real wiki thumbnail, full name, displayed value and rarity color. Cards retain wiki order and scroll as consecutive messages, without page buttons. Messages hold up to ten cards within Discord's combined 6,000-character embed limit. The verified snapshot produces 172 messages, including Lost 2 Rewards. Military Base contains 115 cards in 12 messages. Seven entries have no wiki image and explicitly say so.

`item-index-tables.mjs` builds the cards under render revision `native-picture-cards-v2`. Item source links belong in descriptions, not `embed.url`: Discord deduplicates equal embed URLs and would hide cards sharing a source page. Thumbnail URLs are restricted to the wiki's image CDN. Wiki attribution appears once per batch.

`item-index-threads.mjs` publishes bounded batches and stores thread/message identities in D1. Each successful readback persists its payload hash, source snapshot, render revision, verification time, and observed thumbnail counts. Interrupted jobs skip verified messages and continue at the remaining cards. Final first/last message readbacks gate completion. Expected request-budget yields retry next tick without a failure delay. Once all collections are current, a bounded read-only audit checks delayed Discord thumbnail resolution after 30 seconds; unresolved images are revisited at most once every five minutes without changing messages or collection readiness. Uncertain creation receipts, missing-message suffix repairs and rate limits remain recoverable. Existing verified collection links stay available while updates run. Military Base is prioritized during migration.

`item-index-cleanup.mjs` removes verified bot-created thread notices and the retired category panels while preserving collection threads and their messages. It uses a journal, a verified canary, bounded batches and before/after checks. New thread notices are also cleaned after future source additions. The existing landing message is retained.

Legacy controls still open the corresponding full-collection link. Categories above Discord’s 25-option limit remain available through a private picker without enlarging the public panel. `item-index-transport.mjs` validates legacy interaction payloads, bounds reply work and retains sanitized diagnostics; tokens and raw error bodies are never stored. The old chart endpoints remain compatible with previously issued URLs but are not used by the new panels.

## Deployment and live verification

The existing `syndicate-discord` Worker keeps its production bindings, secrets, Durable Object classes and ordinary `* * * * *` schedule. A separate `0-59 * * * *` schedule runs only the index job once per minute, isolating its request budget from the existing bot jobs. Successful wiki fetches remain gated to once per hour; failed fetches retry after 15 minutes. Publishing handles at most four collections and 36 thread API requests per tick, with a shared 42-request Discord cap for the complete index invocation (below the hosting plan’s 50 external-request limit). Interrupted work resumes from saved message identities on the next tick. The verified Workers subdomain is `syndicate-hub`, making the chart origin `https://syndicate-discord.syndicate-hub.workers.dev`. Recheck the account subdomain before changing the public chart origin.

Use `redirect: 'manual'` for the fixed wiki endpoint. The existing compatibility date `2026-10-01` does not enable `fetch_redirect_error`; a literal `redirect: 'error'` fails before making the request. Redirect responses are rejected as unsuccessful source updates.

`python3 discord/tools/pack-worker.py /tmp/worker-upload.json.gz` packages the complete 15-module Worker, including the resvg WebAssembly and two Inter font modules. Upload JavaScript as `application/javascript+module`, WASM as `application/wasm`, and fonts as `application/octet-stream`, with `index.js` as main module. The Cloudflare content-only endpoint preserves all settings. Never replace a multi-module deployment with only `index.js`.

The original deployment on 2026-12-20 verified all 35 collections/1,568 entries, successful scheduled sync and the channel/message readbacks. The picture-card revision replaces the wrapped text tables while retaining the same threads, source snapshot and hourly refresh. Channel `1584161793129848982`, landing message `1584161795499626518`. The public `/item-index/status` route exposes only counts, source freshness and snapshot identity; operational errors remain in D1. Chart URLs are immutable per snapshot and older snapshots remain available for seven days.

Run all bot tests with `node --test discord/test/*.test.mjs`. The tests cover existing bot features plus wiki parsing, atomic sync, error retention, duplicate prevention, picture-card rendering, incremental thread publication and recovery, compact dropdown coverage, legacy interaction delivery, notice-cleanup preservation/recovery, dedicated cron routing, request budgets and chart compatibility.


Native rollout verification completed at 2026-12-20T11:29:46Z: all **35 distinct threads** were ready and verified, containing **43 distinct table messages** and all **1,568 source entries**. Group counts were 12 regular areas, 8 limited collections, 14 special sources and 1 admin-event collection. All three category panels passed Discord message readback, and the main panel was verified after the final tables at 11:29:25Z. No thread, directory or panel publication errors remained.

Category message IDs: Special Sources `1584169301286330490`, Limited Events `1584169303299727434`, Admin Events `1584169306239930380`. The existing main panel remains `1584161795499626518`. Source freshness and the hourly schedule remain unchanged by table publication.


Compact layout verification completed at 2026-12-20T11:47:49Z. The parent channel history contains **exactly one message**, the retained compact landing panel with four dropdowns. All **35 thread-created notices** and **3 retired category panels** are verified removed. Before/after content checks preserved every collection’s first and last table messages (all 43 messages in this snapshot); all **35 threads** remain ready. The cleanup audit reports no remaining notices, no pending operations and no error. The compact panel’s four dropdowns were verified against Discord’s message response.


## Picture-card rollout verification

Completed at 2026-12-20T22:23:27.092Z: all **35 collection threads** are ready under `native-picture-cards-v2`, with **172 consecutive messages** containing all **1,568 item cards**. Discord readbacks confirm **1,561 of 1,561 supplied wiki pictures have resolved dimensions**; seven source entries genuinely have no image and are labeled unavailable. The parent channel contains exactly one compact menu. The wiki check at 2026-12-20T22:01:00.392Z succeeded; no source, panel, thread or image-audit errors remain.

Seven resized CDN URLs initially failed to display in Discord. Their cards now use the original files on the same wiki CDN: Hazmat Gas Mask, Clown Fish, Mining Sack, Shop Metal Detector, Angklung, Snorkeling Goggles and Sharks Exhaust. The fallback is restricted to those exact source-image paths. All seven original URL transformations and the foreign-host rejection were checked, then every image was verified live. The preceding full bot suite passed 163 tests. Image audits also retain unresolved item names/URLs for diagnosis without altering user messages.
