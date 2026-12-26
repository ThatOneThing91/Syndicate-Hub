# Plot Studio 4.43

## Resume a partially built plot

Select the existing save and use **Check Spots**. Review the destination and the number of matches before confirming **Paste / Repair**. You can keep the same save.

**Paste / Repair** skips the nine known vehicle types on your own plot and on a friend's plot. Vehicles stay in the save with their original item numbers. They contribute nothing to the build's order list, move list, progress or remaining work, even if some are already parked correctly. **Check Spots** shows the full save and logs the main build count separately. You can review saved vehicle positions there without ordering anything.

- Modern and Wooden Large Floor Podiums keep their saved heights. Guest repairs can move loose spares up a verified tall guide. A blocked or unconfirmed layer holds the rest of that column.
- Basic Cylinders use the saved rotation between the model and its child part to determine which dimension is the length. Plot Studio measures a single cylinder directly even if the model also contains metadata. **Copy Log** shows the saved, requested and actual dimensions for size mismatches. A genuine size mismatch stays unresolved.
- On your own plot, the confirmation can offer chair and table corrections alongside missing placements. Placements may cost in-game currency. Only uniquely identified furniture shown in the preview is eligible for this trial, which stops at the first unverified move.
- **Check Spots** can identify an outdoor object that landed several studs above or below its target. For [outdoor height corrections](#check-outdoor-items) on your own plot, open **Build** and preview with **Paste / Repair**. An unanswered order cannot establish whether the game rejected an item because of availability, cost or placement rules.

## Build on a friend's plot

Select a saved base and choose the owner's username under **Build For**. On their plot, open the game's **Build** menu. Keep it open and check that the banner shows the intended owner and a positive allowance. Tap **Paste / Repair** to preview, then check the destination and tap again to confirm.

If Build hides the copier, the window returns with the same selection and preview. If you minimized it, tap the purple diamond to reopen it. Restoring the window never confirms a purchase. You still need to tap **Confirm Repair** yourself.

The banner can show a display name even when **Build For** lists a username. If a name matches multiple players, Plot Studio stops before placing anything. An explicit @handle must match the owner's username. If the target changes, reopen Build on the intended plot and preview again.

Guest placements use the game's active Build editor. Keep it open throughout the build. Plot Studio checks the editor's owner before sending orders and verifies a placement on the selected plot before sending a batch. If orders stop appearing, check the allowance and use **Check Spots** before retrying. No session ID needs to be entered or shared.

Guest previews skip your personal move report. At step 5, look for **Checking guest editor** and then **Preparing confirmation**. If the editor cannot confirm the owner, reopen Build on the intended plot and start a fresh preview.

On an empty plot, the confirmed transfer indexes the saved decks and supports before sending the first order. **Copy Log** shows when indexing finishes. The progress label uses the player's normal UI and a failed label update does not interrupt indexing. Closing the Build menu, changing owners or losing the allowance still stops guest orders. Keep the game's existing target selected throughout the transfer.

### Move selling squares to saved positions on a friend's plot

Guest repairs leave Modern and Wooden Large Floor Podium purchases to the owner. Select **Saved First** and use **Move Podiums** for an independent run with no purchases. For a new stack where you are standing, leave **Stand Here** selected and follow [Stack Sell Area](#stack-sell-area). You can also include podium moves in a regular repair.

1. Check existing podiums before adding any. For a floor position, the owner can place a loose spare of the saved type on that floor, away from the target. Leave it ungrouped.
2. Select the save and owner under **Build For** and open the game's **Build** menu. Tap **Stand Here** to switch to **Saved First**, then tap **Move Podiums**.
3. Check the purple highlights. An existing spare of the same type can look identical to a new one. Confirm only if every highlighted podium is intended to move. **Copy Log** lists the starting and saved positions.
4. Tap the same button, now labeled **Confirm** with a count, within 30 seconds. **Stop** cancels the preview. Changes to a selected source or target require a fresh preview.

Ordinary guest moves require a spare on the same storey within 0.10 studs of the saved height. A verified upright guide can make higher layers eligible on that storey. **Check Spots** marks the next held selling position in each column in cyan. **Paste / Repair** can still repair other pieces. It never flattens the saved stacks or buys replacement podiums.

### Place a guide separately for a saved guest stack

1. Choose **Saved First**, select the owner and save, open **Build** and check that the bottom square of each stack matches. Use **Move Podiums** to fill an empty base first. Keep the remaining loose spares away from the target.
2. Tap **Guide Shape** to preview one tall Basic Cube for a stack that needs one. The yellow preview shows a 1 × 1 stud post with a vertical face through the bottom selling center. Its height comes from the measured housing and the saved layers. Plot Studio also recognizes a suitable upright cube already centered on the stack.
3. Check the preview and the owner's allowance. **Buy 1 Guide?** can spend in-game currency and leaves the cube on the plot. Confirm within 30 seconds or tap **Stop**. This action buys only the guide. A missing response holds that order for review. Check **Copy Log** for the location before placing anything manually.
4. Once the guide verifies, tap **Move Podiums**, review the purple spares and confirm. Plot Studio tries the saved positions from the bottom up. It checks the guide and resulting square after each move. If Build keeps a square on the floor, stop and check the first raised layer manually before ordering another guide.
5. Repeat the guide preview for the next stack if needed. Each stack uses one guide across its layers. Added guides stay separate from the blueprint and its completion count.

The guide gives the editor a side to snap against. Acceptance depends on the game's Build rules. With **Saved First** on a guest plot, **Move Podiums** only moves existing pieces. **Paste / Repair** can still order shapes that are part of the original save.

The preview offers up to 30 moves, starting with the lowest eligible positions. Saved positions can come from a grouped stack. Only separate, ungrouped items on the destination are eligible. Plot Studio checks the same unique item at its saved position and rotation before moving the next one. During **Move Podiums**, an unconfirmed move pauses further moves. If the game closes Build or changes the target, the transfer stops. A disappearing vehicle cannot interrupt a podium-only run.

Already matched items stay in place. When there are extra compatible spares, **Paste / Repair** gives other eligible placements and corrections priority. Use **Move Podiums** to review the spare selection separately. If only that selection is eligible, **Paste / Repair** can also offer **Move Only**. Review the purple highlights before confirming. A podium-only pass sends no purchase requests. Switching buttons starts a new preview.

When a position falls between whole studs, guest moves use the quarter-stud grid or a finer step exposed by the editor. The copier sends the saved position and checks the returned position and rotation. A square near several layers can be reused when only one layer matches its height, orientation and footprint. A tie still requires review.

If the editor rounds a layer horizontally by at most 0.10 studs, Plot Studio can continue when the same square lands on the expected grid point directly over a verified layer. It checks the height, rotation, housing and selling space. **Check Spots** still reports the offset. The saved coordinates and exact match count stay unchanged for that layer.

If a move fails, check **Copy Log** for **Guest result**. It shows the requested position, observed position and difference for the selected item. **Stayed at source** means that item was still at its starting position at the end of verification. It does not identify the server's reason. During **Move Podiums**, red marks the selected square for 30 seconds and cyan shows the intended selling position when available. A fresh preview prioritizes another available column. Check the new selection before confirming.

### Finish a guest build

Use **Paste / Repair** for the main build. **Copy Log** lists possible placements, pieces waiting for support, moves and held podiums. **Next Spot** only shows targets. **Move Podiums** only handles selling squares.

On a partly verified plot, if the first loose item stays missing and the plot remains stable, Plot Studio sets aside that catalog entry for the run and checks a different approved item individually. It also verifies the first ordinary shelf of each type before ordering more. A second unanswered check stops orders. On an empty plot, the first unanswered placement still stops the run.

If an approved piece stays at its original position, a full repair skips dependent moves and rechecks the next independent item against the preview. A known vehicle with a unique ID can leave during the transfer. Missing build objects, an unclear vehicle identity, a changed owner or a lost allowance can still pause the run.

If a previous repair verified pieces that now appear missing, the regular guest preview warns you when a matching progress record is available. Let the plot finish loading and check those locations before confirming a purchase. **Copy Log** lists up to 32 affected entries. If the set of possible orders changes between taps, review the new preview.

**Paste / Repair** automatically previews eligible podium moves in purple and aligned chair or outdoor height corrections in amber. Review both colors before confirming. The repair can spend the owner's in-game allowance on other missing pieces. It handles loose shapes on accessible floors before loose props. **Check Spots** reports remaining differences.

Each guest confirmation allows one order per missing outdoor spot. A successful placement elsewhere cannot trigger another order for that spot on pass two. After three recorded attempts, guest repairs hold a missing outdoor piece for review. If the owner places one later, the next preview checks it against the save. **Copy Log** shows the owner, plot slot and attempt count. The same owner on a different slot has a separate progress file, so check for existing pieces before confirming.

If an outdoor item stays at its starting position after two separately confirmed moves, Plot Studio sets that move aside while other work continues. A change to the source item, position or planned move can make it eligible again. To retry an unchanged move after correcting a problem in Build, reselect the owner under **Build For**. This clears the move hold while preserving the order history.

Saved chair, palm and elevator positions can come from a group. The guest repair can move an individually identified loose copy on the correct floor. Items grouped on the destination plot stay in place. For chair 72, a missing floor tag is accepted only when the saved spot is on F1 and the upright, aligned chair rests near the plot base. A generic Furniture entry must have the same specific chair name as the saved item. **Copy Log** lists reasons for holding height corrections.

When a Bottle Palm Tree is already on the grid and its saved horizontal coordinates fall between steps, **Keep palm X/Z** offers a height-only move. Elevators use a finer editor grid when available. If no step can reach the 0.10-stud tolerance, the preview can offer a height-only move at the current grid point. **Copy Log** shows the expected horizontal difference. Anything still more than 0.10 studs from the saved position stays unresolved.

If several palms could match a spot, use **Check Spots** and **Next Spot**. **Copy Log** lists the floor, plot coordinates and rotation for up to six candidates. Plot Studio leaves all candidates in place. A distant palm on a confirmed different floor does not block a retry on the target floor.

For guest builds with up to 64 outstanding spots and no unresolved roof or extra temporary copies, tap **Check Spots** and then **Next Spot** to cycle through remaining chair and outdoor targets, including vehicles. Cyan marks the target. Red identifies a uniquely matched displaced item when available. The guide makes no moves or purchases. **Copy Log** separates unresolved podiums, vehicles, chairs, other outdoor items and the remaining pieces.

## Stack Sell Area

**Stand Here** is the default. A stack contains 15 selling squares including the bottom one. You can start without a save. A selected save cannot change the starting location while **Stand Here** is selected.

1. Open the game's **Build** menu on the intended plot. For another player's plot, select **Build For** and check the owner and allowance.
2. Stand on a single flat selling square. For a partial column of Large Floor Podiums, stand on its top square. Plot Studio follows the aligned layers down to the bottom and counts them toward 15.
3. Set **Stacks** to the number of columns. Extra columns extend to the right of the starting square, following its orientation. For two stacks starting with one bottom square, leave 29 matching loose squares on the same floor.
4. Choose an action below. Check the preview while still standing on the starting square. A yellow post is a proposed guide that can cost in-game currency. Green marks an existing guide. Purple highlights the squares selected to move.
5. Tap the same button to confirm within 30 seconds. **Stop** cancels a preview. Changing the anchor, count, action or selected spares requires another preview. Keep Build open until verification finishes.

| Button | Your plot | Guest plot |
| --- | --- | --- |
| **Move Podiums** | Moves existing matching spares in the active Build editor. No chair diagnostic is needed. | Moves loose Modern or Wooden Large Floor Podiums supplied by the owner. |
| **Stack Sell Area** | Can buy missing squares to match the base's type, orientation and finish. | Uses the owner's existing squares. |

**Move Podiums** never buys replacement squares. In **Stand Here** mode, either button can offer to buy one missing guide per column. To move a full stack from a single base, set **Stacks** to 1 and provide 14 loose squares of the same type and finish. Keep the loose squares ungrouped and away from the stack. Existing stacks and occupied saved selling positions are protected. If a preview reports too few spares, check their floor, finish and placement before adding more.

Each column uses one tall Basic Cube with a side through the selling center. It stays on the plot. Plot Studio checks the base, guide and each layer from the bottom up. If the game leaves a square at its starting location, check that layer in Build. A refusal stops further moves and never triggers a replacement purchase.

Tap **Stand Here** to switch to **Saved First** for saved positions. **Stack Sell Area** uses the selected save's columns of 15. On your own plot, provide the bottom square for each column. On a guest plot, **Move Podiums** in **Saved First** opens the separate saved-position repair tool. Use **Guide Shape** if a guide is missing. Switch back to **Stand Here** for a new row.

The count accepts 1–800 stacks, subject to space, inventory, build limits and the 12,000-piece blueprint limit. The move report for **Paste / Repair** applies to general repairs. Its status does not disable the dedicated stack controls.

## Copy and repair saved bases

Select a saved base or copy a visible plot. **Check Spots** compares that blueprint with your own plot and makes no edits. Let your plot finish loading first. **Copy Log** lists sample differences in plot-local coordinates. A standard match requires a distinct object within 0.10 studs and 1° of the saved pose, with the expected dimensions and storey when available. Walls can swap ends, but both ends must line up.

## Check outdoor items

**Check Spots** marks vertically displaced outdoor items in red and their saved boxes in cyan. **Copy Log** gives the signed height correction in studs. A short Outdoor 280 whose bottom sits just above the next deck can use that higher floor even when the save has an older floor label. A previously tracked item retains its identity. If two objects coincide and the saved tracking information is unavailable, check them manually.

On your own plot, **Paste / Repair** can correct the height of an elevator, Bottle Palm Tree, Round Garden Bush, Garden Bonsai or Garden Pond without a chair report. Keep your own **Build** menu open. When a verified diagnostic exists, Plot Studio continues using it. An invalid report still requires review.

1. Select your save. Open **Build** on your plot and tap **Paste / Repair**.
2. Review the amber items and the source and target positions in **Copy Log**. The preview offers up to 12 corrections at a time. A candidate needs a unique loose model on the saved floor, matching size and rotation, within 0.20 studs horizontally and half a storey vertically (at most 7.5 studs).
3. Tap **Confirm Moves** for a purchase-free pass. **Confirm Repair** can also order independent missing items, which may cost currency. The preview expires after 30 seconds. A changed source, target or editor requires another preview.
4. Plot Studio checks the same item against its saved position and rotation. An unconfirmed move pauses the remaining moves. A fresh preview prioritizes other corrections. Check the floor and the item in Build before retrying.

The main build still excludes vehicles. A palm beneath an upstairs target cannot fill a different downstairs target. When several palms match, inspect them before moving anything. After three unanswered orders for one of the five outdoor types above, automatic orders for that spot are held. A later arrival can still match or qualify for a move.

When the only remaining issues are up to 12 vertically displaced outdoor items, **Check Spots** reveals **Next Spot** above your saved bases. Tap it to isolate one item for 30 seconds. Red marks the current item and cyan marks its saved box. The signed X, Y and Z offsets use the plot axes. The angle shows how far the orientations differ. Each tap checks the plot again and skips corrected items. Use **Check Spots** to return to the overview.

When only vertical outdoor offsets remain and no move is eligible, **Paste / Repair** opens this read-only guide. With a verified move sample, the preview shows how many items can move. Confirming that preview only attempts those moves and never orders replacement items. The game can still reject an adjustment. Check the result before continuing.

**Guide only** displays the difference between the saved and current positions. **Moves off** means no move request went out. Check the line below it or **Copy Log** for the reason. When a move is sent, Plot Studio checks the same item on your plot. If the item stays at its original height, the panel reports that height and its target. Automatic movement pauses on an unconfirmed result to avoid moving other pieces while the first move is unresolved.

## Start a large build

Select the saved base and tap **Paste / Repair**. Check the destination plot name. When no build pieces are visible, the preview skips matching against an empty plot. If your plot is still loading, wait for it to appear before confirming. Tap **Confirm Repair** to build. The builder checks supports, ownership and the destination again before ordering.

The preview displays five steps and elapsed seconds. It finds your plot and progress file, scans the destination, compares saved pieces, checks floor access, then prepares confirmation. A slow upper-floor access check holds that level while ground-floor work can proceed. **Copy Log** shows the last preview step and any pending access checks. Use **Paste / Repair** again after access is confirmed to finish held pieces.

You can switch from a pending preview to a single floor by tapping its button. Tap the same floor again to confirm a deck repair. For the full base use **Paste / Repair**. **Stop** cancels a pending check or an active build. If a preview stalls for 20 seconds without progress, the controls reset and **Copy Log** identifies the last step.

## Roof conflicts

If **Check Spots** reports an **off** barrel or gable, inspect the existing roof before ordering anything else. A second roof at that location could overlap the first one. The copier leaves existing roofs in place.

## Check Wooden Large Floor Podiums

1. Load your existing base and tap **Check Spots**. The cyan guide shows each unresolved selling area for 30 seconds. A short white bar points along the selling point’s forward direction. A small cyan marker shows a center only. Red highlights identify nearby misplaced podiums or overlapping shelves.
2. Check **Copy Log** for the target source. **Saved** uses the original selling points captured with 4.13. **Original** recovers data from the same visible source owner, object ID and unchanged pose. **Inferred** uses a majority of at least two matching live podiums with the same geometry. **Model only** checks the pivot and available model bounds. It cannot confirm the original selling area. Older saves stay unchanged.
3. Use **Paste / Repair** to preview the remaining work. Confirm after reviewing the targets and cost. Measured areas may touch edges. An intersection with a live selling area or a competing saved podium holds the affected placement. A podium that is present but facing the wrong direction is never purchased again to fix its angle. On your own plot, podium moves still require a verified move sample. Check red items in the editor when moves are off.

Podiums use 0.01 stud and 0.15° pose tolerances. Each new capture stores the model-relative position and rotation of named selling points and any measured width and depth. The target keeps its recorded height and free rotation. Only small rounding errors near a quarter-stud coordinate or cardinal angle are removed. If the model pivot changes, the copier can realign it only when the housing and every selling point agree. The decorative bounding box can extend past the selling area. Its overlap alone does not block a purchase.

## Finish a nearly complete build

Open the same saved base and press **Check Spots**. The five floor buttons inspect the saved decks. Use **Paste / Repair** for individual objects and openings. Leave verified floors in place.

- **Copy Log** lists all issues when 64 or fewer remain, including totals by missing item type. Barrel and gable roof entries compare saved and live attributes when available. **Bounds only** means the save lacks a separate width and depth. A curved roof's model bounds can differ from the building footprint. Review the existing roof before placing another. Repair never sells or resizes an existing roof.
- After three previous attempts, repair normally tests one repeatedly missing shelf, barrel roof or gable roof per ID and level. It holds the rest of that group until the test piece verifies. With 13 to 64 unresolved entries, **Check Spots** marks up to 12 missing shelf locations in cyan. For Wooden Large Floor Podiums it can show up to 24 targets.
- For a nearly complete build with up to 64 unresolved entries, **Paste / Repair** checks repeatedly missing Wooden Large Floor Podiums at up to two distinct saved heights per floor. It starts with a less-tried spot and uses fewer overlapping boxes to break ties. It waits for each arrival before continuing. If a spot fails, other spots at that height wait. A displaced, unassigned copy pauses further requests for review.
- **Copy Log** reports visible podiums, matching models, checked selling points and the number of targets with measured dimensions. Each podium gets at most one placement request per run. If a placement stays unconfirmed, check the indicated spot and any warning in the editor before trying again.
- Very thin upright cubes that cross a storey boundary use their center and height to correct stale floor labels. Repair removes small measurement errors from basic cube and cylinder dimensions while keeping the saved verification targets.

- A **grid offset** means the object is present at the nearest quarter-stud point and still outside tolerance. Repair keeps the saved coordinates and never buys a replacement for that offset. If the editor lists a finer grid, Plot Studio can use it for outdoor items and lights. Correcting a horizontal grid offset alone requires a verified move sample. A coarse grid that would miss the target leaves the offset unresolved.
- When 12 or fewer spots remain, **cyan boxes** show saved bounds for other missing items and blocked openings for 30 seconds. These are local guides. A cyan box does not count as a placed object. **Copy Log** shows the missing item's saved model name when available, size, target and recorded attempts.
- On a later repair, an unassigned item of the same category and ID elsewhere on your plot can indicate a delayed arrival. Check that item before ordering another. If it is the right piece, move it into the cyan box and check again.
- Some older saves flagged two parallel walls as possible hosts for a closed door. Repair can now attach it when only one wall is flush and both the saved and current geometry rule out the other wall. For an unexplained link to a single wall, the log can suggest a manual installation. Close the door and check again. If the link remains unclear, close the original door and capture the source under a new name.

## Repair a missing upstairs ceiling or deck

1. Open the existing save and run **Check Spots**. Plot Studio reads the dimensions of thin `Ceilings 40` panels from older saves in memory. A new copy is unnecessary for these panels.
2. Inspect the outlines on your own plot. **Red** marks conflicts or an unexpected panel from a previous request. **Amber** marks existing objects with room for a separate ceiling. Leave the amber objects in place during repair. **Check Spots** outlines up to 12 objects for 30 seconds. **Copy Log** lists the blocker position, dimensions, vertical gap and how many pieces need the panel.
3. Tap **F2** and then **F2 FIX?** to repair just the deck above the ground floor. Check the preview for possible charges. If placement pauses at a ceiling, inspect the result and **Copy Log** before retrying.
4. Once the supports are verified, use **Paste / Repair** and confirm to finish the lights and other fixtures.

When a thick object has the same ceiling ID as a thin saved panel, the checker projects its rotated dimensions onto the panel's vertical axis. More than 0.02 studs of clearance allows a separate panel. The existing object stays in place and does not count as deck support. A new request that produces another misplaced object pauses the build. Check the result before trying again.

The ceiling placement method is experimental. The script uses a sized `PlaceFloor` request with the original ceiling category, item ID, box center, width and depth. A new capture preserves the ceiling's source storey when consistent with the surface. For V4.4 saves, it infers the room immediately below the surface. The first missing ceiling must verify before the script proceeds with others. If a later large panel fails to appear, smaller ceiling tiles can fill the saved rectangle. A ceiling and a floor above it are checked separately.

## Saved bases

**Copy Plot** waits briefly for the visible pieces to finish loading. It checks separate folders with the same name and looks inside grouped structures. If you see a missing upstairs floor in an older save, stand near the original build with the upper floor visible and copy again. Use **Save Base** with a new name to keep both versions.

To remove a save, select its row on the right. Tap **Delete Base**, check the displayed name, then tap **Delete?** within 12 seconds. **Stop** or a different selection cancels the preview. Deleting a save removes only that local blueprint or session entry. Your built plot, progress files and diagnostic stay intact. If the device cannot delete files, the save stays listed.

### Upload one selected save to GitHub

Start Plot Studio with your private upload loader. Keep that loader private. Anyone with a copy can submit builds. The ordinary public loader still works for building. It has no upload access.

1. Use **Save Base** first for a fresh capture. Select the saved row you want on the right. Editing the name box alone does not change which save is selected.
2. Tap **Upload GitHub · Public** once. This submits the selected JSON, including any creator and plot metadata, for publication in the [public SavedBases folder](https://github.com/ThatOneThing91/Syndicate-Hub/tree/main/SavedBases). No sign-in is required in the menu. Local progress and diagnostic files are excluded.
3. **GitHub queued** means the inbox accepted the file. The GitHub job checks the queue on a five-minute schedule and can run later. You can leave after it queues. Keep a local copy until **GitHub verified** appears or you see the file on GitHub. The in-game receipt check lasts up to 30 minutes. A queued upload expires after seven days if publication fails.

Backups use the save name plus a content fingerprint. Changed files get their own versions. Uploading the same bytes under the same name reuses the same file. Uploads require HTTP request support and a valid blueprint of 1–12,000 pieces up to 8 MiB. Session saves can also be uploaded.

To restore a backup, download the raw JSON from SavedBases, place it in `SyndicateHub/SavedBases` under a unique name ending in `.json` and reopen Plot Studio. **Delete Base** only removes the local or session copy.

## Read the five floor buttons

Each button shows the number of deck pieces and the total number of parts on that level, including the deck. **F1** is ground, **F5** is the fifth level. The game uses numbers 0 through 4. Plot Studio passes the corresponding number with each placement. It leaves your editor view alone.

- **F2 Deck 0** with **49 parts** means the save has upstairs objects but no recognized floor there. Check the original before confirming a paste. Plot Studio cannot recover geometry that never made it into the save. It leaves stair openings and unsaved areas alone.
- **F3 21/21 parts only** means all 21 saved objects on that level match and the save contains no floor slabs there. The button checks the count without ordering a floor. It cannot confirm whether the original had additional geometry outside the save.
- **F2 3/8** after **Check Spots** means three of eight saved deck pieces on the second floor are verified. **Copy Log** separates regular slabs from possible platforms and lists requests and results for each level.

Plot Studio checks heights in older saves in memory. It uses the actual bounds of a piece when its pivot sits elsewhere. Thin, horizontal shapes and structural or ceiling panels at least 6 by 6 studs near an upper storey boundary count as possible platforms. This is a geometry estimate. The original item type, size and placement are preserved. A platform never gets split into generic floor tiles.

## Repair a specific floor

Tap **F2** to preview just the second floor. Check the slab and platform counts, then tap **F2 FIX?** to confirm. The other four buttons work the same way. A floor repair leaves walls, doors, furniture and other storeys alone. Placing pieces can cost currency. **Stop** or **Check Spots** cancels a pending preview.

**Paste / Repair** checks levels in order. It builds each saved deck before that level's walls, then handles roofs, openings and other items. It checks for late arrivals and retries uncovered areas. If none of the saved deck pieces on an upper level can be verified, the builder holds that level's other pieces and still tries later floors.

- If the level is locked or a slab overlaps another floor, review the warning before continuing. Repair never removes existing pieces. A fountain or railing resting on a missing saved slab and a lamp touching its underside will wait for that slab.
- If a large upper slab fails to appear after the normal request and a settling period, **Paste / Repair** can use smaller floor tiles inside its footprint. The preview shows the maximum number of fallback tiles. These can cost game currency. A missing response pauses that slab. After an interruption, **Check Spots** recognizes existing tiles and reports gaps.

Horizontal floors can match by equivalent rectangular coverage, including a quarter turn with width and depth swapped. Repair only fills gaps it can measure using aligned, non-overlapping rectangles. **Sync Finishes** checks each tile of a completed slab separately.

## Repair a build

1. For an older copy with missing windows or an open ceiling, let the original plot load, close the doors if possible, then use **Copy Plot** and **Save Base** under a new name. Older saves still load, but they may lack nested openings and upper slabs. **Copy Log** shows the number of linked openings and floors captured at each level.
2. Run **Check Spots** on your own plot. If the log reports a solid wall behind an existing door or window, move that misplaced item aside in build mode and check again. Leave the supporting wall in place. The checker looks for solid rectangular wall parts at the center of an opening. It cannot verify every mesh cutout or whether a door swings freely.
3. Tap **Paste / Repair** once. The button shows **Checking...** while the script reads your plot. Check the destination and any overlap warning. Placing items can cost game currency.
4. Tap the same button when it says **Confirm Repair** or **Confirm Overlap**. A new risk requires another preview. Unrelated objects loading between taps leave the preview intact. Plot Studio scans between structural stages, attaches each snapped opening using its matched destination wall, and holds ceiling lamps that depend on a missing upper slab. It skips ambiguous openings and levels the game reports as locked.
5. Use **Stop** to interrupt the transfer. Select the same base and run **Check Spots** before resuming. The copier stores progress locally and never sells or bulldozes anything.
6. Use **Sync Finishes** to apply colors and materials to matching pieces. It tests each kind of piece separately. **Copy Log** shows which changes were observed. A sampled finish represents the whole object. Separate wall faces and multicolor details may differ.

## Enable automatic moves

Direct paste and spot checks work without setup. To enable general repairs that require a move report, run [PlotStudio_Diagnostic.lua](PlotStudio_Diagnostic.lua) once on your own plot. Look for **Plot diagnostics: capturing**. A snapshot alone cannot verify a move. Select the finest grid offered in build mode. Pick an ordinary free-standing chair, start a move and cancel it. Move the same chair to a new spot and wait for it to settle. Press **Finish + Copy Report**. The diagnostic writes a local file and copies its contents to the clipboard. Keep the report private.

Press **Check Spots** in Plot Studio. Look for **Move sample verified**. If it says **Moves off**, see **Copy Log**. General moves and temporary placements require a valid report with a verified item ID and final position. Without a report, the dedicated stack controls and the limited chair, table and outdoor previews can still work.

When enabled, repair can move a uniquely identified free-standing item. If direct placement fails, it looks for an unoccupied spot on the same storey, places one temporary item, and verifies its new destination GUID before moving it to the saved location. The search checks each surface before trying wider rings and aligns the temporary pivot in plot coordinates. Small grid corrections run after temporary placements. A failed move pauses further staging. If no temporary item appears, the script holds the order and can still correct existing pieces. A ground light with verified bounds can receive a horizontal adjustment. Lights are never placed temporarily. Review any remaining temporary item before retrying. Wooden Large Floor Podiums, walls, floors, possible platforms, roofs, windows, doors and grouped objects are excluded from temporary placement.

## Local tests

With the Luau CLI on your path, run `python tests/test_plotstudio.py -v` from the repository root. Set `LUAU` to the executable path if needed. The Plot3 replay uses the measured roof and podium data, reconstructs missing axes and fills out the rest of the 903-piece layout with simulated pieces. It checks the 882 initial matches, both guided roof repairs and the two podium height groups. The 4.13 replay uses all 23 reported missing positions, simulated orientations, 37 measured stand-ins and 843 other objects. It checks overlap holds, exact position and rotation, and duplicate prevention. Additional simulations cover rejected, late and misplaced podiums, the 352-piece build, touch controls, deletion failures, rotated plots, grouped floors, storefront openings, moves and finishes. These tests run offline.

Run `python3 tests/test_plot_save_sync.py` and `node --test tests/plotstudio_backup.mjs` for the upload queue and publisher tests. The Luau suite also covers the menu, receipt handling, and saved and custom multi-stack runs.
