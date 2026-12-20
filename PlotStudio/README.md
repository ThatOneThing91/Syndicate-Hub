# Plot Studio 4.2

Select a saved base or copy a visible plot. **Check Spots** compares that blueprint with your own plot and makes no edits. Let your plot finish loading first. **Copy Log** lists sample differences in plot-local coordinates. A match requires a distinct object within 0.10 studs and 1° of the saved pose, with the expected dimensions and storey when available. Walls can swap ends, but both ends must line up.

## Check an upper deck

Run **Check Spots** on the existing save first. **Copy Log** breaks down the saved and verified floor slabs by level. Level 0 is the ground floor. Level 1 is the first upper deck.

- If the level has items and no saved slabs, check the original plot. Let the upper floor load before making a fresh copy. Some designs use shapes as flooring. Plot Studio leaves unsaved areas alone, including stair openings.
- If the level is locked or a slab overlaps another floor, review the warning before continuing. Repair never removes existing pieces. A fountain or railing resting on a missing saved slab and a lamp touching its underside will wait for that slab.
- If a large upper slab fails to appear after the normal request and a settling period, **Paste / Repair** can use smaller floor tiles inside its footprint. The preview shows the maximum number of fallback tiles. These can cost game currency. A missing response pauses that slab. After an interruption, **Check Spots** recognizes existing tiles and reports gaps.

Horizontal floors can match by equivalent rectangular coverage, including a quarter turn with width and depth swapped. Repair only fills gaps it can measure using aligned, non-overlapping rectangles. **Sync Finishes** checks each tile of a completed slab separately.

## Repair a build

1. For an older copy with missing windows or an open ceiling, let the original plot load, close the doors if possible, then use **Copy Plot** and **Save Base** under a new name. Older saves still load, but they may lack nested openings and upper slabs. **Copy Log** shows the number of linked openings and floors captured at each level.
2. Run **Check Spots** on your own plot. If the log reports a solid wall behind an existing door or window, move that misplaced item aside in build mode and check again. Leave the supporting wall in place. The checker looks for solid rectangular wall parts at the center of an opening. It cannot verify every mesh cutout or whether a door swings freely.
3. Press **Paste / Repair** to review the destination and the number of existing items that may move. Check the overlap warning before confirming. Placing items can cost game currency.
4. Confirm to place missing pieces. Plot Studio scans between structural stages, attaches each snapped opening using its matched destination wall, and holds ceiling lamps that depend on a missing upper slab. It skips ambiguous openings and levels the game reports as locked.
5. Use **Stop** to interrupt the transfer. Select the same base and run **Check Spots** before resuming. The copier stores progress locally and never sells or bulldozes anything.
6. Use **Sync Finishes** to apply colors and materials to matching pieces. It tests each kind of piece separately. **Copy Log** shows which changes were observed. A sampled finish represents the whole object. Separate wall faces and multicolor details may differ.

## Enable automatic moves

Direct paste and spot checks work without setup. To enable moves, run [PlotStudio_Diagnostic.lua](PlotStudio_Diagnostic.lua) once on your own plot. Pick an ordinary free-standing chair, start a move and cancel it. Move the same chair to a new spot and wait for it to settle. Press **Finish + Copy Report**. The diagnostic writes a local file and copies its contents to the clipboard. Keep the report private.

Press **Check Spots** in Plot Studio. Look for **Move sample verified**. If it says **Moves off**, see **Copy Log**. The copier requires a readable local report and a supported move example whose item ID and final position can be verified. An unavailable or unfamiliar move format leaves automatic movement and temporary placement disabled.

When enabled, repair can move a uniquely identified free-standing item. If direct placement fails, it looks for an unoccupied spot on the same storey, places one temporary item, and verifies its new destination GUID before moving it to the saved location. A failed move pauses further staging. Review any remaining temporary item before retrying. Walls, floors, roofs, windows, doors and grouped objects are excluded from temporary placement.

## Local tests

With the Luau CLI on your path, run `python tests/test_plotstudio.py -v` from the repository root. Set `LUAU` to the executable path if needed. The tests simulate plot geometry, grouped floors, storefront openings, delayed placement, moves and finishes. They do not contact a live game.
