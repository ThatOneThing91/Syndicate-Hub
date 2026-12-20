import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {parseItemGridHTML,parseWikiResponse,catalogValidationError,decodeWikiText} from '../src/wiki-parser.mjs';
const payload = JSON.parse(readFileSync(new URL('./fixtures/items-wiki-sample.json',import.meta.url),'utf8'));
const catalog = parseWikiResponse(payload,{fetchedAt:'2026-12-20T10:00:00.000Z'});
const section = id => catalog.sections.find(s => s.id === id);
function completeCatalog() {
  const next=structuredClone(catalog);
  next.sections=Array.from({length:12},(_,n)=>({...structuredClone(catalog.sections[0]),id:`Area_${n}`,name:`Area ${n}`,items:Array.from({length:50},()=>({...catalog.sections[0].items[0]}))}));
  next.totalSections=next.sourceGridCount=12;next.totalItems=600;
  return next;
}
function htmlCard({name='Known Item',href='/wiki/Known_Item',src='https://static.wikia.nocookie.net/storagehunters/images/a/ab/Known.png',value='$12',rarity='rare'} = {}) {
  return `<div class="item-data-card item-data-card--${rarity}" data-price="12"><div class="item-data-card&#95;&#95;name"><a href="${href}">${name}</a></div><div class="item-data-card__image"><img src="data:image/gif;base64,placeholder" data-src="${src}"></div><div class="item-data-card__price"><span>${value}</span></div></div>`;
}
function tinyHTML(card = htmlCard()) {
  return `<h2><span id="Area_Items">Area Items</span></h2><h3><span id="Junk_Yard">Junk Yard</span></h3><div class="item-data-grid">${card}</div>`;
}
test('authentic small wiki excerpt preserves every selected grid and card', () => {
  assert.equal(catalog.revision,11430);
  assert.equal(catalog.totalSections,6);assert.equal(catalog.totalItems,9);
  assert.equal(catalog.sourceGridCount,6);
  assert.equal(catalog.fetchedAt,'2026-12-20T10:00:00.000Z');
  assert.deepEqual(catalog.sections.map(s=>s.items.length),[2,1,1,1,3,1]);
  assert.equal(catalogValidationError(completeCatalog()),null);
});
test('source order, rarity, prices and image links are preserved', () => {
  const first = section('Junk_Yard').items[0];
  assert.equal(first.name,'Cardboard Hat');assert.equal(first.value,'$40');assert.equal(first.rarity,'rare');assert.equal(first.sortPrice,40);
  assert.equal(first.itemURL,'https://storagehunters.fandom.com/wiki/Cardboard_Hat');
  assert.match(first.imageURL,/Cardboard_Hat.png/);
  assert.equal(section('Alien_Market').items[0].value,'32.1%');
  assert.equal(section('Alien_Market').items[0].sortPrice,null);
  assert.equal(section('Alien_Invasion').columns,5);
});
test('missing wiki images remain placeholders without losing records', () => {
  const shrimp=section('Fish_2').items.find(i=>i.name==='Shrimp');
  assert.ok(shrimp);assert.equal(shrimp.imageURL,null);assert.equal(shrimp.value,'$10');
});
test('a real supplementary reward table is preserved independently', () => {
  assert.deepEqual(catalog.supplementalTables[0].rows,[['Index Collected','Reward'],['5','5 💎'],['15','+14% Luck'],['23','+14% Luck']]);
});
test('decodes numeric and common named entities, including encoded class underscores', () => {
  assert.equal(decodeWikiText('A&amp;B &#x1F4E6; &#95; &quot;'), 'A&B 📦 _ "');
  const item=parseItemGridHTML(tinyHTML(htmlCard({name:'Rubik&#39;s &amp; Cube'}))).sections[0].items[0];
  assert.equal(item.name,"Rubik's & Cube");
});
test('source links are limited to the wiki and images to its CDN path', () => {
  const item=parseItemGridHTML(tinyHTML(htmlCard({href:'https://evil.invalid/wiki/Item',src:'http://127.0.0.1/private'}))).sections[0].items[0];
  assert.equal(item.itemURL,null);assert.equal(item.imageURL,null);
});
test('invalid API responses, errors, nameless cards and truncated grids fail safely', () => {
  assert.throws(()=>parseWikiResponse({error:{code:'ratelimited'}}),/ratelimited/);
  assert.throws(()=>parseWikiResponse({parse:{title:'Other',revid:1,text:{'*':tinyHTML()}}}),/Items page/);
  assert.throws(()=>parseWikiResponse('{'),SyntaxError);
  assert.throws(()=>parseItemGridHTML(tinyHTML(htmlCard({name:''}))),/no name/);
  assert.throws(()=>parseItemGridHTML(tinyHTML().slice(0,-6)),/incomplete/);
});
test('initial incomplete catalogs are rejected', () => {
  assert.match(catalogValidationError(parseItemGridHTML(tinyHTML())),/too small/);
});
test('removed sections and unexpectedly reduced sections retain last-good data', () => {
  const original=completeCatalog();
  // Use 13 sections so deleting one still passes the initial minimum-size check.
  original.sections.push({...structuredClone(original.sections[0]),id:'Area_12',name:'Area 12'});
  original.totalSections++;original.sourceGridCount++;original.totalItems+=50;
  const missing=structuredClone(original);missing.sections.splice(0,1);missing.totalItems-=50;missing.totalSections--;missing.sourceGridCount--;
  assert.match(catalogValidationError(missing,original),/section disappeared/);
  const shrunk=structuredClone(original);shrunk.sections[0].items.splice(0,11);shrunk.totalItems-=11;
  assert.match(catalogValidationError(shrunk,original),/shrank unexpectedly/);
  const normal=structuredClone(original);normal.sections[0].items.pop();normal.totalItems--;
  assert.equal(catalogValidationError(normal,original),null);
});
test('an invalid changed markup with duplicate anchors does not overwrite data', () => {
  const h=tinyHTML()+tinyHTML();
  assert.throws(()=>parseItemGridHTML(h),/Duplicate wiki section/);
});

test('unsupported future section IDs are rejected before publishing broken controls', () => {
  for (const id of ['x'.repeat(71),'Area:New']) {
    const next=completeCatalog();next.sections[0].id=id;
    assert.ok(catalogValidationError(next),'Unsafe navigation ID should retain the previous snapshot');
  }
  const valid=completeCatalog();valid.sections[0].id='x'.repeat(70);
  assert.equal(catalogValidationError(valid),null);
});
