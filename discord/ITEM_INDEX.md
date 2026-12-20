# Storage Hunters item index

The bot mirrors the visual collection grids on [Storage Hunters Wiki — Items](https://storagehunters.fandom.com/wiki/Items). The source currently uses item cards containing a name, rarity color, image and price or drop chance. It is not a conventional item-price table. Preserve the wiki's card order: it follows the collection book, rather than a price sort.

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
