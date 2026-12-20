import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {parseWikiResponse} from '../src/wiki-parser.mjs';
import {buildAreaThreadMessages,buildItemCard,itemCardImageURL,wrapTableCell,itemTableRow,safeTableText,TABLE_RENDER_REVISION,ITEM_CARD_BATCH_LIMIT,ITEM_CARD_EMBED_TEXT_LIMIT,ITEM_RARITY_COLORS} from '../src/item-index-tables.mjs';

const image='https://static.wikia.nocookie.net/storagehunters/images/5/5f/Cardboard_Hat.png/revision/latest/scale-to-width-down/119?cb=20260725004222';
const item=(name,value='$79,811.90',rarity='legendary')=>({name,value,rarity,imageURL:image,itemURL:'https://storagehunters.fandom.com/wiki/Cardboard_Hat'});
const area=items=>({id:'Junk_Yard',name:'Junk Yard',group:'Area Items',sourceURL:'https://storagehunters.fandom.com/wiki/Items#Junk_Yard',items});
const options={checkedAt:'2026-12-20T11:00:00Z',revision:11430};
function assertLimits(messages) {
 for(const message of messages) {
  assert.deepEqual(message.allowed_mentions,{parse:[]});
  assert.equal(message.components,undefined);assert.equal(message.attachments,undefined);
  assert.ok((message.content || '').length<=2000);assert.ok(message.embeds.length<=ITEM_CARD_BATCH_LIMIT);
  let total=0;
  for(const embed of message.embeds) {
   assert.ok(embed.title.length<=256);assert.ok(embed.description.length<=4096);
   assert.equal(embed.image,undefined);assert.equal(embed.url,undefined);
   total+=embed.title.length+embed.description.length+(embed.footer?.text || '').length;
  }
  assert.ok(total<=ITEM_CARD_EMBED_TEXT_LIMIT);
  assert.equal(message.embeds.filter(e=>e.footer).length,1);assert.match(message.embeds.at(-1).footer.text,/CC BY-SA/);
 }
}
const allCards=messages=>messages.flatMap(message=>message.embeds).filter(embed=>!embed.title.includes('Rewards'));

test('all116 entries get individual native picture cards in source order without page controls',()=>{
 const source=area(Array.from({length:116},(_,index)=>item('Index item '+String(index+1).padStart(3,'0'))));
 const messages=buildAreaThreadMessages(source,options);assertLimits(messages);
 assert.equal(messages.length,12);const cards=allCards(messages);assert.equal(cards.length,116);
 assert.deepEqual(cards.map(card=>card.title),source.items.map(entry=>entry.name));
 assert.ok(cards.every(card=>card.thumbnail?.url.includes('format=png')));
 assert.match(messages[0].content,/Complete index/);assert.match(messages.at(-1).embeds.at(-1).footer.text,/of 116/);
 assert.doesNotMatch(JSON.stringify(messages),/Page \d|item_index:page/);
 assert.equal(TABLE_RENDER_REVISION,'native-picture-cards-v2');
});

test('duplicate item or collection links never set embed.url and cannot hide cards',()=>{
 const source=area([item('First shared source'),item('Second shared source'),{...item('Missing link one'),itemURL:null},{...item('Missing link two'),itemURL:null}]);
 const cards=allCards(buildAreaThreadMessages(source,options));assert.equal(cards.length,4);
 for(const card of cards)assert.equal(card.url,undefined);
 assert.match(cards[0].description,/\[Wiki item\]/);assert.match(cards[2].description,/\[Wiki collection\]/);
});

test('each card keeps its value and full rarity, with a matching rarity color',()=>{
 const source=area([item('Chance item','3.5%','rare'),item('Unknown item','?','lost'),item('Zero item','$0','legendary')]);
 const cards=allCards(buildAreaThreadMessages(source,options));
 assert.match(cards[0].description,/\*\*Value:\*\* 3\.5% · \*\*Rarity:\*\* Rare/);
 assert.match(cards[1].description,/\*\*Value:\*\* \?/);assert.match(cards[2].description,/\*\*Value:\*\* \$0/);
 assert.equal(cards[0].color,ITEM_RARITY_COLORS.rare);assert.equal(cards[2].color,ITEM_RARITY_COLORS.legendary);
});

test('missing or unsafe wiki photos are explicitly labeled without invented images',()=>{
 const bad=['https://evil.invalid/photo.png','http://static.wikia.nocookie.net/storagehunters/images/photo.png','https://user@static.wikia.nocookie.net/storagehunters/images/photo.png','https://static.wikia.nocookie.net/anotherwiki/photo.png','https://static.wikia.nocookie.net:444/storagehunters/images/photo.png',null];
 for(const value of bad)assert.equal(itemCardImageURL(value),null);
 const cards=allCards(buildAreaThreadMessages(area(bad.map((url,index)=>({...item('Missing '+index),imageURL:url}))),options));
 for(const card of cards){assert.equal(card.thumbnail,undefined);assert.match(card.description,/Wiki image unavailable/);}
 const good=itemCardImageURL(image);assert.match(good,/scale-to-width-down\/240/);assert.match(good,/format=png/);
});

test('full long item names are retained, falling back to description only beyond the title limit',()=>{
 const real='Premium Certificate of Authenticity',veryLong='A'.repeat(500);
 const cards=allCards(buildAreaThreadMessages(area([item(real),item(veryLong)]),options));
 assert.equal(cards[0].title,real);assert.equal(cards[1].title,'Item 2');assert.ok(cards[1].description.includes(veryLong));
 assert.match(cards[1].description,/\$79,811\.90/);
});

test('aggregate6000-character limit splits batches earlier than ten when needed without dropping entries',()=>{
 const source=area(Array.from({length:25},(_,i)=>item('Item '+i,'V'.repeat(1000),'legendary')));
 const messages=buildAreaThreadMessages(source,options);assertLimits(messages);
 assert.ok(messages.length>3);assert.deepEqual(allCards(messages).map(c=>c.title),source.items.map(i=>i.name));
});

test('changed check timestamps alter only the first message content',()=>{
 const source=area(Array.from({length:25},(_,index)=>item('Item '+index)));
 const before=buildAreaThreadMessages(source,options),after=buildAreaThreadMessages(source,{...options,checkedAt:'2026-12-20T12:00:00Z'});
 assert.notEqual(before[0].content,after[0].content);assert.deepEqual(before[0].embeds,after[0].embeds);assert.deepEqual(before.slice(1),after.slice(1));
});

test('untrusted text and bad source links cannot introduce ping permissions or arbitrary hyperlinks',()=>{
 const source=area([{...item('Test ``` @everyone\u202e item\nnext','*unknown*'),itemURL:'javascript:alert(1)'}]);
 const messages=buildAreaThreadMessages(source,{...options,lastError:'secret diagnostic'});assertLimits(messages);
 assert.doesNotMatch(JSON.stringify(messages),/secret diagnostic|javascript:|\u202e/);
 assert.match(messages[0].content,/last saved wiki data/);assert.match(messages[0].embeds[0].description,/\\\*unknown\\\*/);
});

test('actual wiki excerpt preserves every item card and Lost2 reward row',()=>{
 const catalog=parseWikiResponse(JSON.parse(readFileSync(new URL('./fixtures/items-wiki-sample.json',import.meta.url),'utf8')));
 for(const source of catalog.sections) {
  const messages=buildAreaThreadMessages(source,{...options,supplementalTables:catalog.supplementalTables});assertLimits(messages);
  const cards=allCards(messages);assert.deepEqual(cards.map(card=>card.title),source.items.map(entry=>entry.name));
  cards.forEach((card,index)=>{assert.ok(card.description.includes(source.items[index].value));assert.equal(!!card.thumbnail,!!source.items[index].imageURL);});
 }
 const lost=catalog.sections.find(section=>section.id==='Lost_2');
 if(lost){const messages=buildAreaThreadMessages(lost,{...options,supplementalTables:catalog.supplementalTables});const rewards=messages.at(-1).embeds[0];assert.match(rewards.title,/Rewards/);assert.match(rewards.description,/\+14% Luck/);}
});

test('oversized records fail visibly; legacy table helpers stay compatible',()=>{
 assert.throws(()=>buildAreaThreadMessages(area([item('x'.repeat(5000))]),options),/exceeds/);
 assert.throws(()=>buildAreaThreadMessages(area([]),options),/must contain items/);
 const name='Premium Certificate of Authenticity';assert.equal(wrapTableCell(name,24).join(' '),name);
 assert.match(itemTableRow(item(name)),/\$79,811\.90/);assert.equal(safeTableText('A```B').replace(/\u200b/g,''),'A```B');
 assert.match(buildItemCard(item('Single'),area([]),0).title,/Single/);
});
