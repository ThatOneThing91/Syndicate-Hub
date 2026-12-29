import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';

// Run the production scheduled handler with job boundaries replaced by spies.
// Importing the whole worker would require Cloudflare-only runtime classes.
const source=readFileSync(new URL('../src/index.js',import.meta.url),'utf8');
const cronDeclaration=source.match(/export const ITEM_INDEX_CRON\s*=\s*([^;]+);/)?.[1];
const handler=source.slice(source.indexOf('async scheduled(event,env,ctx){'),source.indexOf('\n async fetch(req,env,ctx)'));
assert.ok(cronDeclaration);assert.ok(handler.startsWith('async scheduled('));
const regularJobs=`refreshCommunityPanelPresentation
ensureBetaHubAccess verifyPurgeCommand sendBirthdayAnnouncements ensureSuggestionsChannel ensureCommunityIntroChannels
introStudioDiagnostics memberJoinDiag ensureClubNightPollPreview applyShadowRoleIcons ensureRobloxAchievementRoles
ensureRobloxRoleReferenceChannel verifyUnlinkCommand verifyAdminLinkCommand maintainRobloxUsernameRoles maintainRobloxUnlinks
syncLinkedRobloxAccounts syncPublicRobloxAccounts flushShadowMemberLeaveNotifications ensureShadowLeaveTestMessage
refreshWelcomeMemberStats reconcileRecentJoins configureNativeJoinGreeting ensureClubEventPanel cleanupEndedClubEvents
removeObsoleteGetKeyDescription maintainFeatureChannel maintainMutationsReferenceChannel moveMutationsChannelBelowRules
maintainScriptReleaseFeed cleanupUnwantedReleaseMessage retirePurchaseFlow ensureStaffTicketTables ensureStaffTicketPanel
retryStaffTicketDeletions ensurePlatformPanel syncExistingKeyAccessPanel maintainCommunitySetup ensureWelcomeStickerPool
refreshExecutorStatus refreshRobloxUpdates sendExecutionLogs managementPost checkDepartedIssuances backfillMemberRoles syncMemberRoles`.split(/\s+/);
function fixture(indexJob,pepperDisabled=false){
 const calls=[],errors=[],pending=[];
 const globals={GUILD_ID:'1563067666170646558',APPLICATION_ID:'1563150574805983252',discordApi:()=>{},console:{error:(...args)=>errors.push(args)},
  maintainItemIndexFeature:async(env,options)=>{calls.push('item-index');assert.equal(options.guildId,globals.GUILD_ID);assert.equal(options.applicationId,globals.APPLICATION_ID);assert.equal(options.discordApi,globals.discordApi);await indexJob?.();}};
 for(const name of regularJobs)globals[name]=async()=>{calls.push(name);};
 globals.runShadowPepper=async(env,options)=>{calls.push('shadow-pepper');assert.equal(options.applicationId,globals.APPLICATION_ID);assert.equal(options.maxJobs,20);return {disabled:pepperDisabled};};
 globals.maintainPepperSquads=async()=>{calls.push('pepper-squad-maintenance');};
 globals.runShadowPeppersLetterCleanup=async()=>{calls.push('pepper-letter-cleanup');};
 globals.runShadowPeppersEmojiTransfer=async()=>{calls.push('pepper-emoji-transfer');};
 const routed=runInNewContext(`const ITEM_INDEX_CRON=${cronDeclaration};({cron:ITEM_INDEX_CRON,${handler}})`,globals);
 const env={DISCORD_BOT_TOKEN:'fixture',MEMBER_JOIN_GATEWAY:{getByName(name){assert.equal(name,'member-join-listener');return{async fetch(){calls.push('member-gateway');}};}}};
 const ctx={waitUntil(p){pending.push(p);}};
 return {...routed,env,ctx,calls,errors,pending};
}

test('dedicated catalogue cron awaits only item-index work in its own invocation',async()=>{
 let release;const blocked=new Promise(resolve=>{release=resolve;});const f=fixture(()=>blocked);
 assert.equal(f.cron,'0-59 * * * *');
 let finished=false;const running=f.scheduled({cron:f.cron},f.env,f.ctx).then(()=>{finished=true;});
 await Promise.resolve();assert.deepEqual(f.calls,['item-index']);assert.equal(finished,false);assert.equal(f.pending.length,0);
 release();await running;assert.equal(finished,true);assert.deepEqual(f.calls,['item-index']);assert.equal(f.errors.length,0);
});

test('ordinary cron keeps every existing job and never starts catalogue maintenance',async()=>{
 const f=fixture();await f.scheduled({cron:'* * * * *'},f.env,f.ctx);await Promise.all(f.pending);
 assert.deepEqual([...f.calls].sort(),[...regularJobs,'member-gateway'].sort());assert.equal(f.errors.length,0);
});

test('catalogue failure stays isolated instead of falling through to ordinary jobs',async()=>{
 const f=fixture(()=>{throw Error('fixture outage');});await f.scheduled({cron:f.cron},f.env,f.ctx);
 assert.deepEqual(f.calls,['item-index']);assert.equal(f.pending.length,0);assert.equal(f.errors[0][0],'item index maintenance');
});

test('Shadow Pepper setup has a separate invocation and never starts other server jobs',async()=>{
 const f=fixture();await f.scheduled({cron:'*/1 * * * *'},f.env,f.ctx);
 assert.deepEqual(f.calls,['shadow-pepper']);assert.equal(f.pending.length,0);assert.equal(f.errors.length,0);
});

test('a temporarily enabled setup trigger does not poll squads even after migration completes',async()=>{
 const f=fixture(undefined,true);await f.scheduled({cron:'*/1 * * * *'},f.env,f.ctx);
 assert.deepEqual(f.calls,['shadow-pepper']);assert.equal(f.pending.length,0);assert.equal(f.errors.length,0);
});

