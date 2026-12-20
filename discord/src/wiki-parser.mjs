// Storage Hunters wiki card-grid reader. No DOM or eval; suitable for Workers.
export const WIKI_ORIGIN = 'https://storagehunters.fandom.com';
export const WIKI_PAGE = `${WIKI_ORIGIN}/wiki/Items`;
export const WIKI_API = `${WIKI_ORIGIN}/api.php?action=parse&page=Items&prop=text%7Csections%7Ctemplates%7Crevid&format=json`;

const VOID = new Set(['area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr']);
const ENTITIES = {amp:'&',lt:'<',gt:'>',quot:'"',apos:"'",nbsp:' ',bull:'•',middot:'·',ndash:'–',mdash:'—',hellip:'…',times:'×',copy:'©',reg:'®',trade:'™'};
export function decodeWikiText(value) {
  return String(value ?? '').replace(/&(#x[\da-f]+|#\d+|[a-z][\da-z]+);/gi, (whole, entity) => {
    if (entity[0] !== '#') return ENTITIES[entity.toLowerCase()] ?? whole;
    const n = entity[1].toLowerCase() === 'x' ? parseInt(entity.slice(2),16) : parseInt(entity.slice(1),10);
    return n > 0 && n <= 0x10ffff && !(n >= 0xd800 && n <= 0xdfff) ? String.fromCodePoint(n) : '�';
  });
}
function clean(value) { return decodeWikiText(value).replace(/\s+/g,' ').trim(); }
function attributes(tag) {
  const out = Object.create(null);
  const body = tag.replace(/^<\/?[\w:-]+/,'').replace(/\/?\s*>$/,'');
  for (const match of body.matchAll(/([^\s=<>/]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g)) {
    out[match[1].toLowerCase()] = decodeWikiText(match[2] ?? match[3] ?? match[4] ?? '');
  }
  return out;
}
function classes(attrs) { return new Set((attrs.class || '').split(/\s+/)); }
function wikiURL(href) {
  if (!href) return null;
  try {
    const url = new URL(href,WIKI_ORIGIN);
    return url.origin === WIKI_ORIGIN && url.pathname.startsWith('/wiki/') ? url.href : null;
  } catch { return null; }
}
function imageURL(src) {
  if (!src) return null;
  try {
    const url = new URL(src);
    return url.protocol === 'https:' && url.hostname === 'static.wikia.nocookie.net' && url.pathname.startsWith('/storagehunters/images/') ? url.href : null;
  } catch { return null; }
}

export function parseItemGridHTML(html, metadata = {}) {
  if (typeof html !== 'string' || html.length === 0 || html.length > 8_000_000) throw new Error('Wiki HTML is missing or outside the supported size limit.');
  const sections = [], tables = [], stack = [];
  let group = '', current = null, heading = null, grid = null, card = null, field = null;
  let table = null, row = null, cell = null;
  let skipped = 0, cardCount = 0, gridCount = 0;

  const endAt = (depth) => {
    if (field && field.depth >= depth) {
      card[field.key] = clean(field.text);
      field = null;
    }
    if (card && card.depth >= depth) {
      if (!card.name) throw new Error('An item card has no name; wiki markup may have changed.');
      const {depth:_,...item} = card;
      current.items.push(item);
      card = null;
      cardCount++;
    }
    if (grid && grid.depth >= depth) grid = null;
    if (cell && cell.depth >= depth) { row.cells.push(clean(cell.text)); cell = null; }
    if (row && row.depth >= depth) { table.rows.push(row.cells); row = null; }
    if (table && table.depth >= depth) {
      const {depth:_,...result} = table;
      tables.push(result);table = null;
    }
    if (heading && heading.depth >= depth) {
      const name = clean(heading.text);
      if (heading.level === 2) { group = name; current = null; }
      else {
        current = {id: heading.anchor || name.replace(/\s/g,'_'), name, group, sourceURL: `${WIKI_PAGE}#${encodeURIComponent(heading.anchor || name.replace(/\s/g,'_'))}`, columns:4, items:[]};
        sections.push(current);
      }
      heading = null;
    }
  };

  for (const match of html.matchAll(/<!--[\s\S]*?-->|<![^>]*>|<\/?[a-zA-Z][\w:-]*(?:"[^"]*"|'[^']*'|[^'">])*>|[^<]+/g)) {
    const token = match[0];
    if (token.startsWith('<!--') || token.startsWith('<!')) continue;
    if (token[0] !== '<') {
      if (skipped) continue;
      if (heading) heading.text += token;
      if (field) field.text += token;
      if (cell) cell.text += token;
      continue;
    }
    const tagName = /^<\/?([\w:-]+)/.exec(token)[1].toLowerCase();
    if (token.startsWith('</')) {
      const at = stack.lastIndexOf(tagName);
      if (at === -1) continue;
      endAt(at + 1);
      stack.length = at;
      if (tagName === 'style' || tagName === 'script') skipped = Math.max(0,skipped - 1);
      continue;
    }
    const attrs = attributes(token), cls = classes(attrs);
    const depth = stack.length + 1;
    if (!VOID.has(tagName) && !token.endsWith('/>')) stack.push(tagName);
    if (tagName === 'style' || tagName === 'script') { skipped++; continue; }
    if (skipped) continue;
    if (/^h[234]$/.test(tagName)) heading = {depth,level:Number(tagName[1]),text:'',anchor:attrs.id || ''};
    if (heading && attrs.id) heading.anchor = attrs.id;
    if (cls.has('item-data-grid')) {
      if (!current) throw new Error('Item grid is missing its section heading.');
      grid = {depth};gridCount++;
      if (cls.has('item-data-grid--c3')) current.columns = 3;
      if (cls.has('item-data-grid--c5')) current.columns = 5;
    }
    if (grid && cls.has('item-data-card')) {
      if (card) throw new Error('Nested item card is unsupported.');
      const rarity = [...cls].find(c => c.startsWith('item-data-card--'))?.slice(16) || 'unknown';
      const numeric = attrs['data-price'];
      card = {depth,name:'',value:'',rarity,imageURL:null,itemURL:null,sortPrice: numeric !== undefined && /^-?\d+(?:\.\d+)?$/.test(numeric) ? Number(numeric) : null};
    }
    if (card) {
      if (cls.has('item-data-card__name')) field = {depth,key:'name',text:''};
      else if (cls.has('item-data-card__price') || cls.has('item-data-card__unknown')) field = {depth,key:'value',text:''};
      if (tagName === 'a' && field?.key === 'name') card.itemURL = wikiURL(attrs.href);
      if (tagName === 'img') card.imageURL = imageURL(attrs['data-src'] || attrs.src) || card.imageURL;
    }
    if (tagName === 'table' && cls.has('article-table') && !table) {
      table = {depth,id:current?.id || group,name:current?.name || group,group,sourceURL:current?.sourceURL || WIKI_PAGE,rows:[]};
    }
    if (table && tagName === 'tr') row = {depth,cells:[]};
    if (row && (tagName === 'th' || tagName === 'td')) cell = {depth,text:''};
    if (tagName === 'br') { if (field) field.text += ' '; if (cell) cell.text += ' '; }
  }
  if (card || grid || heading || table) throw new Error('Wiki response is incomplete; an element was not closed.');
  const populated = sections.filter(s => s.items.length);
  const ids = new Set();
  for (const section of populated) {
    if (ids.has(section.id)) throw new Error(`Duplicate wiki section: ${section.id}`);
    ids.add(section.id);
  }
  return {
    schemaVersion:1, sourceURL:WIKI_PAGE, revision: metadata.revision ?? null,
    fetchedAt:metadata.fetchedAt ?? new Date().toISOString(),
    sections:populated, supplementalTables:tables, totalItems:cardCount, totalSections:populated.length,
    sourceGridCount:gridCount,
  };
}

export function parseWikiResponse(payload, options = {}) {
  const json = typeof payload === 'string' ? JSON.parse(payload) : payload;
  if (json?.error) throw new Error(`Wiki API error: ${json.error.code || 'unknown'}`);
  const html = typeof json?.parse?.text === 'string' ? json.parse.text : json?.parse?.text?.['*'];
  if (json?.parse?.title !== 'Items' || !Number.isSafeInteger(json?.parse?.revid)) throw new Error('Wiki response does not identify the Items page and revision.');
  return parseItemGridHTML(html,{revision:json.parse.revid,fetchedAt:options.fetchedAt});
}

// Call before persisting. Returning an error means retain the last good snapshot.
// A sharp change requires review rather than silently erasing an existing index.
export function catalogValidationError(next, previous = null) {
  if (!next || !Array.isArray(next.sections)) return 'Invalid catalog structure.';
  if (next.totalSections < 12 || next.totalItems < 500) return 'Wiki response is too small to contain the complete index.';
  if (next.sourceGridCount !== next.totalSections) return 'Wiki grids could not all be matched to populated sections.';
  if (next.sections.reduce((n,s) => n+s.items.length,0) !== next.totalItems) return 'Wiki item count does not match its sections.';
  for (const section of next.sections) {
    if (!section.id || section.id.length > 70 || section.id.includes(':') || !section.name || !section.items.length || section.items.some(i => !i.name || i.name.length > 500 || i.value.length > 500)) return 'Wiki contains malformed item entries.';
  }
  if (previous?.sections?.length) {
    const byId = new Map(next.sections.map(s => [s.id,s]));
    for (const old of previous.sections) {
      const section = byId.get(old.id);
      if (!section) return `Wiki section disappeared: ${old.name}. Retaining last good snapshot.`;
      if (section.items.length < old.items.length * 0.8) return `Wiki section shrank unexpectedly: ${old.name}. Retaining last good snapshot.`;
    }
  }
  return null;
}
