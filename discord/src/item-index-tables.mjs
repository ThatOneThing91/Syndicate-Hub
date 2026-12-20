/** Native Discord item cards for the complete, scrollable collection threads. */
export const TABLE_RENDER_REVISION = 'native-picture-cards-v2';
export const TABLE_COLUMN_WIDTHS = Object.freeze([24, 10, 9]);
export const TABLE_DESCRIPTION_LIMIT = 3500;
const PURPLE = 0x9b6dff;
const SOURCE = 'https://storagehunters.fandom.com/wiki/Items';
const ATTRIBUTION = 'Storage Hunters Wiki contributors · CC BY-SA';
const widths = TABLE_COLUMN_WIDTHS;

// Keep visible source text while preventing a wiki entry from ending its code
// block, inserting an invisible direction override, or producing a mention.
export function safeTableText(value) {
  return String(value ?? '').replace(/[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/g, ' ')
    .replace(/\s+/g, ' ').trim().replace(/`/g, '`\u200b');
}
const visibleLength = text => [...String(text).replace(/\u200b/g, '')].length;
const pad = (text, width) => text + ' '.repeat(Math.max(0, width - visibleLength(text)));

export function wrapTableCell(value, width) {
  if (!Number.isInteger(width) || width < 1) throw new TypeError('Table width must be positive.');
  const text = safeTableText(value);
  if (!text) return [''];
  const lines = [];
  let remaining = [...text];
  while (remaining.length) {
    let end = 0, used = 0;
    while (end < remaining.length && used < width) {
      if (remaining[end] !== '\u200b') used++;
      end++;
    }
    while (remaining[end] === '\u200b') end++;
    if (end < remaining.length) {
      // Prefer word boundaries; unusually long words are continued intact.
      const boundary = remaining.slice(0, end).lastIndexOf(' ');
      if (boundary > 0) end = boundary;
    }
    const line = remaining.slice(0, end).join('').trimEnd();
    if (line) lines.push(line);
    remaining = remaining.slice(end);
    while (remaining[0] === ' ') remaining.shift();
  }
  return lines.length ? lines : [''];
}

function rowLines(cells, columnWidths) {
  const parts = cells.map((cell, index) => wrapTableCell(cell, columnWidths[index]));
  const length = Math.max(...parts.map(lines => lines.length));
  return Array.from({length}, (_, line) => parts.map((lines, column) => pad(lines[line] || '', columnWidths[column])).join('  ').trimEnd()).join('\n');
}
function tableHeader(headers, columnWidths) {
  return rowLines(headers, columnWidths) + '\n' + columnWidths.map(width => '─'.repeat(width)).join('  ');
}
const HEADER = tableHeader(['ITEM', 'VALUE', 'RARITY'], widths);
const rarityName = value => {
  const text = safeTableText(value || 'Unknown');
  return text.charAt(0).toUpperCase() + text.slice(1);
};
export function itemTableRow(item) {
  return rowLines([item.name, item.value || 'Not listed', rarityName(item.rarity)], widths);
}
function wikiURL(value) {
  try {
    const url = new URL(value || SOURCE);
    if (url.origin === 'https://storagehunters.fandom.com' && !url.username && !url.password && url.pathname.startsWith('/wiki/')) return url.href;
  } catch {}
  return SOURCE;
}
function markdown(value) {
  return safeTableText(value).replace(/[\\*_\[\]<>]/g, '\\$&');
}
function checkedText(checkedAt, lastError) {
  const timestamp = Date.parse(checkedAt || '');
  const checked = Number.isFinite(timestamp) ? `Wiki checked <t:${Math.floor(timestamp / 1000)}:R>.` : 'Updates from the wiki automatically.';
  return (lastError ? 'Showing the last saved wiki data. ' : '') + checked;
}

function chunksOfRows(rows, header, firstPrefix = '', continuationPrefix = '') {
  const chunks = [];
  let current = [], first = 0;
  const budget = prefix => TABLE_DESCRIPTION_LIMIT - prefix.length - header.length - 14;
  for (let index = 0; index < rows.length; index++) {
    const prefix = chunks.length ? continuationPrefix : firstPrefix;
    if (rows[index].length > budget(prefix)) throw new Error('One index table row exceeds the Discord message limit.');
    if (current.length && current.join('\n').length + 1 + rows[index].length > budget(prefix)) {
      chunks.push({first, last:index - 1, rows:current});
      current = []; first = index;
    }
    current.push(rows[index]);
  }
  if (current.length) chunks.push({first, last:rows.length - 1, rows:current});
  return chunks;
}
function codeTable(header, rows) { return '```text\n' + header + '\n' + rows.join('\n') + '\n```'; }

export const ITEM_CARD_BATCH_LIMIT = 10;
export const ITEM_CARD_EMBED_TEXT_LIMIT = 6000;
export const ITEM_RARITY_COLORS = Object.freeze({
  junk:0xb68254,common:0xc0c7d2,uncommon:0x63d58b,rare:0x73adff,
  epic:0xbb8aff,legendary:0xf3c65b,mythical:0xff8acf,lost:0xffa368,limited:0xff7c91,
});
const nativeText = value => String(value ?? '').replace(/[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/g,' ').replace(/\s+/g,' ').trim();
const nativeMarkdown = value => nativeText(value).replace(/[\\`*_\[\]<>]/g,'\\$&');

export function itemCardImageURL(value) {
  if (!value) return null;
  try {
    const url = new URL(value);
    if (url.protocol !== 'https:' || url.hostname !== 'static.wikia.nocookie.net' ||
        url.username || url.password || (url.port && url.port !== '443') ||
        !url.pathname.startsWith('/storagehunters/images/')) return null;
    // These seven Fandom resize URLs fail in Discord; retain the original wiki files.
    if (["/storagehunters/images/b/b6/Hazmat_Gas_Mask.png","/storagehunters/images/7/72/Clown_Fish.png","/storagehunters/images/6/6e/Mining_Sack.png","/storagehunters/images/8/85/Shop_Metal_Detector.png","/storagehunters/images/7/71/Angklung.png","/storagehunters/images/c/c2/Snorkeling_Goggles.png","/storagehunters/images/e/ee/Sharks_Exhaust.png"].includes(url.pathname.split('/revision/latest')[0])) {
      url.pathname = url.pathname.replace(/\/revision\/latest.*$/, '/revision/latest');
      url.search = '';
      return url.href;
    }
    url.searchParams.set('format','png');
    url.pathname = url.pathname.replace(/\/scale-to-width-down\/\d+/, '/scale-to-width-down/240');
    return url.href;
  } catch { return null; }
}
function itemCardLink(item,area) {
  if (item.itemURL) {
    try {
      const url = new URL(item.itemURL);
      if (url.origin === 'https://storagehunters.fandom.com' && !url.username && !url.password && url.pathname.startsWith('/wiki/'))
        return '[Wiki item](' + url.href.replace(/\(/g,'%28').replace(/\)/g,'%29') + ')';
    } catch {}
  }
  return '[Wiki collection](' + wikiURL(area.sourceURL).replace(/\(/g,'%28').replace(/\)/g,'%29') + ')';
}
const embedLength = embed => (embed.title || '').length + (embed.description || '').length +
  (embed.footer?.text || '').length + (embed.author?.name || '').length +
  (embed.fields || []).reduce((n,field)=>n + field.name.length + field.value.length,0);

export function buildItemCard(item,area,index) {
  const name = nativeText(item.name), value = nativeText(item.value ?? '') || 'Not listed';
  const rarity = nativeText(item.rarity || 'Unknown');
  const displayRarity = rarity.charAt(0).toUpperCase() + rarity.slice(1);
  const image = itemCardImageURL(item.imageURL);
  const embed = {
    title:name.length <= 256 ? name : 'Item ' + (index + 1),
    description:(name.length > 256 ? '**' + nativeMarkdown(name) + '**\n' : '') +
      '**Value:** ' + nativeMarkdown(value) + ' · **Rarity:** ' + nativeMarkdown(displayRarity) +
      '\n' + itemCardLink(item,area) + (image ? '' : '\nWiki image unavailable.'),
    color:ITEM_RARITY_COLORS[rarity.toLowerCase()] || PURPLE,
    ...(image ? {thumbnail:{url:image}} : {}),
  };
  // Do not set embed.url: Discord deduplicates same-URL embeds, which can hide
  // item cards when source entries share an item page or collection fallback.
  if (embed.description.length > 4096 || embedLength(embed) > 5700) throw new Error('One item card exceeds the Discord embed limit.');
  return embed;
}

/**
 * Every item has its own native Discord embed and real thumbnail where the
 * wiki supplies one. Messages are consecutive in a single collection thread;
 * batches are a Discord transport limit, with no user-facing pagination.
 */
export function buildAreaThreadMessages(area, options = {}) {
  if (!area || !Array.isArray(area.items) || !area.items.length) throw new TypeError('A collection must contain items.');
  if (area.items.some(item => !item || typeof item.name !== 'string' || !item.name.trim())) throw new TypeError('Every index item needs a name.');
  const total = area.items.length, cards = area.items.map((item,index)=>buildItemCard(item,area,index));
  const batches = [];
  let embeds = [], first = 0, count = 0;
  const footerFor = (start,end) => `Items ${start + 1}–${end + 1} of ${total} · ${ATTRIBUTION}`;
  const flush = end => {
    const finished = embeds.map(embed=>({...embed}));
    finished[finished.length - 1].footer = {text:footerFor(first,end)};
    batches.push({allowed_mentions:{parse:[]},content:'',embeds:finished});
    embeds = []; count = 0; first = end + 1;
  };
  for (let index=0;index<cards.length;index++) {
    const card = cards[index], size = embedLength(card);
    if (embeds.length && (embeds.length === ITEM_CARD_BATCH_LIMIT || count + size + footerFor(first,index).length > ITEM_CARD_EMBED_TEXT_LIMIT)) flush(index-1);
    if (size + footerFor(first,index).length > ITEM_CARD_EMBED_TEXT_LIMIT) throw new Error('One item card exceeds the Discord message limit.');
    embeds.push(card);count += size;
  }
  if (embeds.length) flush(cards.length-1);
  batches[0].content = '**' + nativeMarkdown(area.name || 'Item index') + ' · Complete index** · ' + total.toLocaleString('en-US') + ' items\n' +
    checkedText(options.checkedAt || area.sourceFetchedAt, options.lastError) +
    (area.group === 'Limited Items' ? '\nWiki archive; event availability may differ.' : '');
  if (batches[0].content.length > 2000) throw new Error('Collection heading exceeds the Discord content limit.');

  const supplemental = options.supplementalTables || options.manifest?.supplementalTables || [];
  for (const table of supplemental.filter(table => table.id === area.id + '_Rewards')) {
    if (!Array.isArray(table.rows) || table.rows.length < 2) continue;
    const rewardWidths = [16,29];
    const rewardHeader = tableHeader([table.rows[0][0] || 'COLLECTED',table.rows[0].slice(1).join(' · ') || 'REWARD'],rewardWidths);
    const rows = table.rows.slice(1).map(row=>rowLines([row[0],row.slice(1).join(' · ')],rewardWidths));
    for (const chunk of chunksOfRows(rows,rewardHeader)) batches.push({
      allowed_mentions:{parse:[]},content:'',
      embeds:[{title:safeTableText(table.name || 'Index rewards').slice(0,256),color:PURPLE,
        description:codeTable(rewardHeader,chunk.rows) + '\n[Wiki rewards](' + wikiURL(table.sourceURL) + ')',footer:{text:ATTRIBUTION}}],
    });
  }
  return batches;
}
