# Plot diamond charm claim — integration pending

This is preparation for a requested feature. It is not loaded by StorageHunters and is not a released toggle.

## Requested behavior

- Add `Auto Claim Charm Diamonds` in Shop automation, immediately after Auto Open Safes.
- Visit the player's own placed gavel with the active Diamond Charm, claim its diamonds, then restore the original position and orientation.
- Limit scheduled trips to once per hour. A distinct, verified ready notification may trigger an earlier trip.
- Avoid duplicate claims, repeated teleports during cooldown, and returning a respawned character to a previous character's position.
- Restore the original living character on cancellation, failure, and a delayed claim response.
- Do not change working bait, mining, shop, or farming behavior to implement this feature.

## Evidence recovered

- The earlier user-supplied Cobalt call was `ReplicatedStorage.Events.UI.CharmClaim:InvokeServer("claim", "64f19ac7-452c-4d62-8165-6c1b9d249560")`. The GUID is an example from that session, not a reusable ID.
- The user subsequently confirmed `CharmClaim:InvokeServer("status", gavelGUID)` and `CharmClaim:InvokeServer("claim", gavelGUID)`, using a different GUID. Status can be checked without making a claim; the returned status schema is still pending.
- Project plot automation finds the local player's plot under `workspace._Plots` by `OwnerUserId`. Generic placed items use `plot.Stock` and `GUID`/`Guid`.
- Earlier user-provided TrophyHelper/charm context describes Diamond Charm item `1455`, `CharmItemId`, `CharmRoll`, and `TrophyUid`. This does not establish which identity the claim remote expects.
- Neither the current script nor inspected historical releases implements CharmClaim or supplies a verified readiness/response schema.
- The user supplied CharmForgeConfig: `ForgedCharmEntry` reads `item.Charm.Entry`; `CountsWhilePlaced` requires a trophy and excludes truthy `IsStockItem`/`ClubhouseLoan`; `ClaimCharms["Diamond Charm"]` is `"Diamonds"`; `ClaimSeconds` is `3600`; `CharmClaim` returns a positive floored `CharmRoll` amount. These establish eligibility, reward type and interval, not readiness. No last-claim timestamp or runtime status fields are present in that module.
- The user then supplied the Charms module directly. Diamond Charm has `ItemId = "1455"`, roll minimum `10`, maximum `50`, step `1`, and the explicit limit `Only your best one counts.` Discovery sorts strongest-first; the live adapter must verify that gavel through status rather than loop through weaker gavels when the strongest is on cooldown. The module's remaining functions generate/reroll/format charm values; none provides readiness state.

## Required before live integration

The user has now supplied the status call and has been asked specifically for its returned `ExpectedResult` while diamonds are ready. Confirm from that evidence:

1. How to identify the active placed gavel and obtain the exact GUID expected by CharmClaim.
2. How to read readiness/cooldown and identify a unique ready notification.
3. The successful claim acknowledgement and any distance requirement.

Do not invent status remote modes or readiness attributes, reuse the historical GUID, or claim that an elapsed hour proves diamonds were collected. Integrate the prepared lifecycle controller only after the game-specific adapter is supported by evidence.

Production is v6.31 (Harvest Brew). No charm release announcement or version bump is appropriate until this feature is integrated, tested, and published.

## Read-only inspection

Run `InspectCharm.lua` in the game, preferably while the gavel has diamonds ready. It finds the player's owned plot, reports placed gavel/trophy attributes and prompt labels, and invokes only the verified read-only `CharmClaim("status", dynamicId)` mode for candidate Diamond Charm gavel IDs. It copies the report to the clipboard and prints it in the executor console. It never claims or moves the player. Paste the report into the project conversation to resolve the missing integration fields. Requests are serialized and capped; a six-second timeout stops further requests.

The isolated controller and its dependency contract are in `Controller.lua` and `Controller-contract.md`. All 27 lifecycle/status scenarios pass with `python run_tests.py /path/to/luau`. `TargetDiscovery.lua` finds dynamic Diamond Charm candidates in the uniquely owned plot; run its separate test with `/path/to/luau test_target_discovery.luau`. These tests do not validate the missing live status parser or claim-result schema.
