# Plot Studio 4.0

Select a saved base or copy a visible plot. **Check Spots** compares that blueprint with your own plot and makes no edits. Let your plot finish loading first. **Copy Log** lists sample differences in plot-local coordinates. A match requires a distinct object within 0.10 studs and 1° of the saved pose, with the expected dimensions and storey when available. Walls can swap ends, but both ends must line up.

## Repair a build

1. Press **Paste / Repair** to review the destination and the number of existing items that may move. Check the overlap warning before confirming. Placing items can cost game currency.
2. Confirm to place missing pieces. A second scan allows delayed placements to appear. A misplaced or ambiguous nearby item is held back from repeat purchases.
3. Use **Stop** to interrupt the transfer. Select the same base and run **Check Spots** before resuming. The copier stores progress locally and never sells or bulldozes anything.

## Enable automatic moves

Direct paste and spot checks work without setup. To enable moves, run [PlotStudio_Diagnostic.lua](PlotStudio_Diagnostic.lua) once on your own plot. Pick an ordinary free-standing chair, start a move and cancel it. Move the same chair to a new spot and wait for it to settle. Press **Finish + Copy Report**. The diagnostic writes a local file and copies its contents to the clipboard. Keep the report private.

Press **Check Spots** in Plot Studio. Look for **Move sample verified**. If it says **Moves off**, see **Copy Log**. The copier requires a readable local report and a supported move example whose item ID and final position can be verified. An unavailable or unfamiliar move format leaves automatic movement and temporary placement disabled.

When enabled, repair can move a uniquely identified free-standing item. If direct placement fails, it looks for an unoccupied spot on the same storey, places one temporary item, and verifies its new destination GUID before moving it to the saved location. A failed move pauses further staging. Review any remaining temporary item before retrying. Walls, floors, roofs, windows, doors and grouped objects are excluded from temporary placement.

## Local tests

With the Luau CLI on your path, run `python tests/test_plotstudio.py -v` from the repository root. Set `LUAU` to the executable path if needed. The tests simulate plot geometry, item replication and move responses. They do not contact a live game.
