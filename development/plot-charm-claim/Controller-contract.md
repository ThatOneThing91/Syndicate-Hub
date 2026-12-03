# Plot charm claim lifecycle draft

This is **not integrated or live**. The user has now verified
`CharmClaim:InvokeServer('status', currentGUID)` and
`CharmClaim:InvokeServer('claim', currentGUID)`. The returned status/reward schemas
are still missing. No readiness fields, target UIDs or ownership attributes are
guessed here.

`Controller.lua` schedules one fallback attempt immediately on first activation,
then one hour after each actual attempt. Set `initialAttempt=false` to wait for a
verified ready signal or the first hour instead. Immediate fallback is labelled
as an attempt; it does not infer that a reward is ready. Toggling or changing the
selection preserves the hourly deadline. A distinct verified readiness cycle can
trigger an earlier attempt.

Construct with `Controller.new(dependencies, options)`. The live adapter must
provide these functions:

| Dependency | Contract |
| --- | --- |
| `now()` | Monotonic seconds. |
| `spawn(fn)`, `delay(seconds, fn)` | Independent scheduler callbacks. |
| `targetResolver(selection)` | Return an opaque target and stable string identity only after verifying it is the active claimable charm/gavel in the player's own plot; otherwise return nil. |
| `character()` | Return the current living character identity and a captured origin pose; return nil if dead or unavailable. |
| `travel(target, character)` | Synchronously move the captured character; return false on failure. |
| `claim(target, character, selection)` | May yield. Normalize the verified server result to true (confirmed), false (rejected), or nil (unconfirmed). |
| `restore(character, origin)` | Synchronously restore the original pose. Return false or throw if restoration failed. |
| `verifiedReady(selection, payload)` | Return a stable ready-cycle token and target identity only after authoritative verification. `payload=nil` asks for the current verified state. Return nil for unknown/unverified state. |
| `report(phase, message)` | Optional status callback. |

Except `claim`, callbacks must not yield. In particular, synchronous travel and
restore prevent a delayed teleport from moving the character after the timeout
has already restored it. The adapter should do any asynchronous discovery before
exposing a cached verified target/readiness state to this controller.

Call `SetEnabled`, `SetSelection`, `NotifyReady`, and periodic `Tick`. Use
`Destroy` when closing/reexecuting the hub. A readiness token must be stable for
one target/cycle and change only for a distinct verified ready cycle; repeated
ticks, duplicate notifications, and notifications arriving during the same trip
do not create duplicate attempts.

The default timeout is eight seconds. At timeout or cancellation, the controller
restores the original living character immediately, but retains the physical
request lock until the yielding claim call exits. A respawned/dead character is
never moved to an earlier character's saved pose. Failed/unconfirmed attempts do
not retry every tick: they retain the hourly deadline unless a distinct verified
ready cycle arrives. Restoration errors are reported rather than called success.

## Readiness-before-travel status gate

`StatusGate.lua` performs only the verified `status` call. Its parser is injected
and must return true/false/nil for confirmed ready, confirmed not ready, or unknown;
it may also return an actual verified ready-cycle token. The fixture's
`fixtureReady` / `fixtureToken` fields are **test data, not game schema**.

The gate's `resolveTarget()` must return a stable model identity plus the current
GUID. If discovery creates fresh records each scan, return the record's stable
model rather than the newly allocated record table. The gate re-resolves before
invocation and before accepting a response. No GUID is hardcoded.

Use `GetReadyTarget()` for the claim controller's target resolver. Thus an hourly
controller deadline can only lead to travel after a fresh parsed ready response.
Notification hints call `RequestCheck()`; they do not authorize travel themselves.
Set the gate's `canRead()` to `not controller:GetState().busy`; the claim adapter
also checks `not gate:IsBusy()` before invoking the verified `claim` mode. These
guards serialize status and claim calls, including queued status callbacks.
Call `gate:MarkAttempt()` on the controller's `travelling` report to consume the
cached readiness. The controller still controls restoration and the hourly
attempt limit; the status gate never moves a character.

Status reads are throttled and retain their RPC lock after timeout until the
invocation exits. The gate defaults to hourly polling as a scaffold; live
not-ready polling can use `intervalSeconds=30`, or a deadline derived from the
actual returned cooldown once its schema is verified. This polling interval is
independent of the controller's hourly **trip** interval. `readyFreshSeconds`
defaults to 15; expired/unknown responses never expose a travel target.

Run the isolated tests with:

```sh
python run_tests.py /path/to/luau
```
