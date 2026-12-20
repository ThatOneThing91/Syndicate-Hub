/** Native Discord tables for the complete, scrollable collection threads. */
export const TABLE_RENDER_REVISION = 'native-table-v1';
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

/**
 * Returns complete message payloads in source collection order. The caller
 * publishes/updates these in one area thread. There are no page controls.
 * checkedAt appears only in the first message, so an unchanged hourly refresh
 * does not require editing every continuation message.
 */
export function buildAreaThreadMessages(area, options = {}) {
  if (!area || !Array.isArray(area.items) || !area.items.length) throw new TypeError('A collection must contain items.');
  if (area.items.some(item => !item || typeof item.name !== 'string' || !item.name.trim())) throw new TypeError('Every index item needs a name.');
  const total = area.items.length, source = wikiURL(area.sourceURL);
  const fullName = markdown(area.name || 'Item index');
  const firstPrefix = '**' + total.toLocaleString('en-US') + ' items · Complete index**\n' +
    checkedText(options.checkedAt || area.sourceFetchedAt, options.lastError) + '\n' +
    (area.group === 'Limited Items' ? 'Wiki archive; event availability may differ.\n' : '') +
    (fullName.length > 220 ? fullName + '\n' : '') + '\n';
  const chunks = chunksOfRows(area.items.map(itemTableRow), HEADER, firstPrefix);
  const messages = chunks.map((chunk, index) => ({
    allowed_mentions:{parse:[]},
    embeds:[{
      title:(index === 0 ? (area.name || 'Item index') + ' · Item Index' : (area.name || 'Item index') + ' · continued').slice(0, 256),
      url:source, color:PURPLE,
      description:(index === 0 ? firstPrefix : '') + codeTable(HEADER, chunk.rows),
      footer:{text:`Items ${chunk.first + 1}–${chunk.last + 1} of ${total} · ${ATTRIBUTION}`},
    }],
  }));
  const supplemental = options.supplementalTables || options.manifest?.supplementalTables || [];
  for (const table of supplemental.filter(table => table.id === area.id + '_Rewards')) {
    if (!Array.isArray(table.rows) || table.rows.length < 2) continue;
    const rewardWidths = [16, 29];
    const rewardHeader = tableHeader([table.rows[0][0] || 'COLLECTED', table.rows[0].slice(1).join(' · ') || 'REWARD'], rewardWidths);
    const rows = table.rows.slice(1).map(row => rowLines([row[0], row.slice(1).join(' · ')], rewardWidths));
    for (const chunk of chunksOfRows(rows, rewardHeader)) messages.push({
      allowed_mentions:{parse:[]},
      embeds:[{title:safeTableText(table.name || 'Index rewards').slice(0,256),url:wikiURL(table.sourceURL),color:PURPLE,
        description:codeTable(rewardHeader,chunk.rows),footer:{text:ATTRIBUTION}}],
    });
  }
  return messages;
}
