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
- Project plot automation finds the local player's plot under `workspace._Plots` by `OwnerUserId`. Generic placed items use `plot.Stock` and `GUID`/`Guid`.
- Earlier user-provided TrophyHelper/charm context describes Diamond Charm item `1455`, `CharmItemId`, `CharmRoll`, and `TrophyUid`. This does not establish which identity the claim remote expects.
- Neither the current script nor inspected historical releases implements CharmClaim or supplies a verified readiness/response schema.

## Required before live integration

The user has been asked for the game client script that references CharmClaim, or the placed-gavel path plus the event fired when diamonds become ready. Confirm from that evidence:

1. How to identify the active placed gavel and obtain the exact GUID expected by CharmClaim.
2. How to read readiness/cooldown and identify a unique ready notification.
3. The successful claim acknowledgement and any distance requirement.

Do not invent status remote modes or readiness attributes, reuse the historical GUID, or claim that an elapsed hour proves diamonds were collected. Integrate the prepared lifecycle controller only after the game-specific adapter is supported by evidence.

Production remains v6.30. No release announcement or version bump is appropriate until the feature is integrated, tested, and published.

## Read-only inspection

Run `InspectCharm.lua` in the game, preferably while the gavel has diamonds ready. It finds the player's owned plot, reports placed gavel/trophy attributes and prompt labels, and reads relevant game client source when the executor supports it. It copies the report to the clipboard and prints it in the executor console. It never calls a remote or moves the player. Paste the report into the project conversation to resolve the missing integration fields.

The isolated controller and its dependency contract are in `Controller.lua` and `Controller-contract.md`. All 16 lifecycle scenarios pass with `python run_tests.py /path/to/luau`; these tests do not validate the missing live game adapter.
