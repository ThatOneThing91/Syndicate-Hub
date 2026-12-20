import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {parseWikiResponse} from '../src/wiki-parser.mjs';
import {buildAreaThreadMessages,wrapTableCell,itemTableRow,safeTableText,TABLE_DESCRIPTION_LIMIT,TABLE_COLUMN_WIDTHS} from '../src/item-index-tables.mjs';

const item=(name,value='$79,811.90',rarity='legendary')=>({name,value,rarity});
const area=(items)=>({id:'Junk_Yard',name:'Junk Yard',group:'Area Items',sourceURL:'https://storagehunters.fandom.com/wiki/Items#Junk_Yard',items});
const options={checkedAt:'2026-12-20T11:00:00Z',revision:11430};
const unspace=value=>String(value).replace(/[\s\u200b]/g,'');
const firstColumn=text=>text.split('\n').map(line=>[...line].slice(0,24).join('')).join('');
const itemNames=text=>[...text.matchAll(/```text\n[^\n]*\n[^\n]*\n([\s\S]*?)\n```/g)].map(match=>firstColumn(match[1])).join('');
function assertLimits(messages) {
  for(const message of messages) {
    assert.deepEqual(message.allowed_mentions,{parse:[]});
    assert.equal(message.components,undefined);
    assert.equal(message.attachments,undefined);
    assert.ok((message.content || '').length<=2000);
    let count=0;
    for(const embed of message.embeds) {
      assert.ok(embed.title.length<=256);
      assert.ok(embed.description.length<=TABLE_DESCRIPTION_LIMIT);
      assert.ok(embed.description.length<=4096);
      assert.equal(embed.image,undefined);
      assert.equal(embed.thumbnail,undefined);
      assert.match(embed.footer.text,/CC BY-SA/);
      count+=embed.title.length+embed.description.length+embed.footer.text.length;
    }
    assert.ok(count<=6000);
  }
}

test('a complete 116-item collection becomes scrollable native tables without image or page controls',()=>{
 const source=area(Array.from({length:116},(_,index)=>item('Index item '+String(index+1).padStart(3,'0'))));
 const messages=buildAreaThreadMessages(source,options);
 assert.ok(messages.length<6);assertLimits(messages);
 const text=messages.map(message=>message.embeds[0].description).join('\n');
 for(let i=1;i<=116;i++)assert.equal(text.split('Index item '+String(i).padStart(3,'0')).length-1,1);
 assert.match(messages[0].embeds[0].description,/Complete index/);
 assert.match(messages.at(-1).embeds[0].footer.text,/of 116/);
 assert.doesNotMatch(text,/Page \d/);
});

test('long names and long words wrap without losing source characters; values and full rarity survive',()=>{
 const name='Premium Certificate of Authenticity';
 assert.equal(wrapTableCell(name,24).join(' '),name);
 const longWord='Supercalifragilisticexpialidocious';
 assert.equal(wrapTableCell(longWord,24).join(''),longWord);
 const row=itemTableRow(item(name));
 assert.match(row,/\$79,811\.90/);assert.match(row,/Legendary/);
 assert.ok(unspace(firstColumn(row)).includes(unspace(name)));
 for(const line of row.split('\n'))assert.ok([...line].length<=TABLE_COLUMN_WIDTHS.reduce((a,b)=>a+b,0)+4);
});

test('market chances, unknown values and zero amounts retain their meanings',()=>{
 const messages=buildAreaThreadMessages(area([item('Chance item','3.5%'),item('Unknown item','?'),item('Zero item','$0')]),options);
 const text=messages[0].embeds[0].description;
 assert.match(text,/3\.5%/);assert.match(text,/Unknown item\s+\?/);assert.match(text,/Zero item\s+\$0/);
});

test('changed check timestamps update only the first table message',()=>{
 const source=area(Array.from({length:150},(_,index)=>item('Long Collection Item '+index)));
 const before=buildAreaThreadMessages(source,options),after=buildAreaThreadMessages(source,{...options,checkedAt:'2026-12-20T12:00:00Z'});
 assert.notDeepEqual(before[0],after[0]);assert.deepEqual(before.slice(1),after.slice(1));
});

test('untrusted wiki control text cannot close a code block or create pings',()=>{
 const source=area([item('Test ``` @everyone\u202e item\nnext','$0'),item('Second')]);
 const messages=buildAreaThreadMessages(source,options);assertLimits(messages);
 const description=messages[0].embeds[0].description;
 assert.equal((description.match(/```/g)||[]).length,2);assert.doesNotMatch(description,/\u202e/);
 assert.equal(safeTableText('A```B').replace(/\u200b/g,''),'A```B');
});

test('last-good status and archived event context appear once without internal errors',()=>{
 const source={...area([item('Seasonal item')]),group:'Limited Items'};
 const messages=buildAreaThreadMessages(source,{...options,lastError:'secret diagnostic'});
 const text=messages[0].embeds[0].description;
 assert.match(text,/last saved wiki data/);assert.match(text,/Wiki archive/);assert.doesNotMatch(text,/secret diagnostic/);
});

test('actual wiki excerpt item content and optional reward rows are retained',()=>{
 const payload=JSON.parse(readFileSync(new URL('./fixtures/items-wiki-sample.json',import.meta.url),'utf8'));
 const catalog=parseWikiResponse(payload);
 for(const source of catalog.sections) {
  const messages=buildAreaThreadMessages(source,{...options,supplementalTables:catalog.supplementalTables});
  assertLimits(messages);
  const text=messages.map(message=>message.embeds[0].description).join('\n');
  for(const entry of source.items) {
   assert.ok(unspace(itemNames(text)).includes(unspace(entry.name)),entry.name);
   assert.ok(text.includes(entry.value),entry.value);
  }
 }
 const lost=catalog.sections.find(section=>section.id==='Lost_2');
 if(lost){const messages=buildAreaThreadMessages(lost,{...options,supplementalTables:catalog.supplementalTables});assert.match(JSON.stringify(messages),/Rewards/);}
});

test('oversized malformed records fail visibly rather than silently truncate',()=>{
 assert.throws(()=>buildAreaThreadMessages(area([item('x'.repeat(5000))]),options),/row exceeds/);
 assert.throws(()=>buildAreaThreadMessages(area([]),options),/must contain items/);
});
