let reports = [], currentRecords = [], historicalSummary = null;
const $ = id => document.getElementById(id);
const safe = s => String(s ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
}[c]));
const fmt = n => Number(n || 0).toLocaleString('en-IN');


async function loadHistoricalSummary() {
  try {
    const response = await fetch('/api/historical-summary');
    if (!response.ok) throw new Error('Summary endpoint unavailable');
    historicalSummary = await response.json();
    const years = Object.keys(historicalSummary.years || {}).sort();
    const select = $('summaryYear');
    select.innerHTML = years.slice().reverse().map(y => `<option value="${safe(y)}">${safe(y)}</option>`).join('');
    if (years.length) {
      select.value = years[years.length - 1];
      renderHistoricalSummary();
    } else {
      $('summaryRows').innerHTML = '<tr><td colspan="7">No structured summary data available.</td></tr>';
    }
    select.addEventListener('change', renderHistoricalSummary);
  } catch (err) {
    const rows = $('summaryRows');
    if (rows) rows.innerHTML = '<tr><td colspan="7">Could not load the structured summary. Check data/historical_training_data.json.</td></tr>';
  }
}

function renderHistoricalSummary() {
  if (!historicalSummary) return;
  const year = $('summaryYear').value;
  const yearData = (historicalSummary.years || {})[year];
  const groups = (yearData && yearData.groups) || [];
  const totalCourses = groups.reduce((sum, g) => sum + Number(g.courses || 0), 0);
  const totalFemale = groups.reduce((sum, g) => sum + Number(g.female || 0), 0);
  const totalParticipants = groups.reduce((sum, g) => sum + Number(g.total || 0), 0);
  $('summaryMetrics').innerHTML = `
    <article><span>Group-course counts*</span><strong>${fmt(totalCourses)}</strong></article>
    <article><span>Total participants across groups</span><strong>${fmt(totalParticipants)}</strong></article>
    <article><span>Female participants</span><strong>${fmt(totalFemale)}</strong></article>`;
  $('summaryRows').innerHTML = groups.length ? groups.map(g => `
    <tr><td>${safe(g.group)}</td><td>${fmt(g.courses)}</td><td>${fmt(g.male)}</td>
    <td>${fmt(g.female)}</td><td>${fmt(g.total)}</td>
    <td>${g.sc == null ? '—' : fmt(g.sc)}</td><td>${g.st == null ? '—' : fmt(g.st)}</td></tr>`).join('')
    : '<tr><td colspan="7">No data for this year.</td></tr>';
  $('summarySource').textContent =
    `Source: ${historicalSummary.metadata?.institution || 'Nadia KVK, Gayeshpur'} annual report ${year}; consolidated ON + OFF campus table. *Summed group-course counts are not necessarily unique sessions. SC/ST values shown as — where they were not captured in the baseline.`;
}

async function init() {
  try {
    reports = await (await fetch('/api/reports')).json();
    await loadHistoricalSummary();
    currentRecords = await (await fetch('/api/current-records')).json();
    $('reportCount').textContent = reports.length;
    $('pageCount').textContent = reports.reduce((n, r) => n + (r.sections || []).length, 0).toLocaleString('en-IN');
    renderHistory();
    renderCurrent();
  } catch (e) {
    $('historicalData').innerHTML = '<p class="empty">Could not load the reports. Start the Flask app and refresh this page.</p>';
  }
}

// Fallback parser for older JSON files that contain extracted text lines only.
// This works best when each data row ends in the 13 expected numeric columns.
function parseLine(line) {
  const parts = String(line).trim().split(/\s+/);
  let start = parts.length;
  while (start > 0 && /^\d[\d,]*$/.test(parts[start - 1])) start--;
  const nums = parts.slice(start).map(x => Number(x.replace(/,/g, '')));
  if (nums.length >= 13) {
    return {
      kind: 'data',
      label: parts.slice(0, start).join(' ') || 'Training theme',
      values: nums.slice(-13)
    };
  }
  return { kind: 'label', label: String(line).trim() };
}

function renderLegacyLines(lines) {
  const rows = (lines || []).map(parseLine).filter(x => x.label);
  if (!rows.length) return '<p class="empty">No readable table data was extracted for this page.</p>';
  return `<div class="table-wrap"><table class="training-table"><thead>
    <tr><th rowspan="2">Thematic area</th><th rowspan="2">Courses</th><th colspan="3">Other</th><th colspan="3">ST</th><th colspan="3">SC</th><th colspan="3">Grand total</th></tr>
    <tr>${['M','F','T','M','F','T','M','F','T','M','F','T'].map(x => `<th>${x}</th>`).join('')}</tr>
    </thead><tbody>${rows.map(r => r.kind === 'data'
      ? `<tr class="data-row"><td>${safe(r.label)}</td>${r.values.map(v => `<td>${fmt(v)}</td>`).join('')}</tr>`
      : `<tr class="theme-row"><td colspan="14">${safe(r.label)}</td></tr>`
    ).join('')}</tbody></table></div>`;
}

// The annual-report PDFs are currently stored as extracted text lines. Turn
// those lines back into the report's category > thematic area > theme outline
// while keeping each numeric row tied to its source label.
function renderLegacyTraining(lines, category, year, sourcePages) {
  const numericPattern = /(?:^|\s)(\d[\d,]*)(?:\s+\d[\d,]*){12}\s*$/;
  const sections = [];
  let section = null;
  let subsection = null;
  let topic = null;
  let otherOrder = ['Other', 'SC', 'ST'];

  const makeSection = title => {
    section = { title, topics: [], rows: [] };
    sections.push(section);
    subsection = null;
    topic = null;
  };
  const makeTopic = title => {
    if (!section) makeSection('Training topics');
    topic = { title, rows: [] };
    (subsection || section).topics.push(topic);
  };
  const valuesToRow = (line, match) => {
    const values = match[0].trim().split(/\s+/).map(v => Number(v.replace(/,/g, '')));
    const label = line.slice(0, match.index).trim();
    return { label: label || 'Training theme', values: values.slice(-13) };
  };
  const romanHeading = text => /^(?:I|II|III|IV|V|VI|VII|VIII|IX|X|XI|XII)\.\s+/.test(text);

  for (const raw of lines || []) {
    const line = String(raw || '').replace(/\s+/g, ' ').trim();
    if (!line) continue;
    const orderMatch = line.match(/^(?:Thematic\s*Area\s+)?(?:Courses\s+)?Other\s+(SC|ST)\s+(ST|SC)$/i);
    if (orderMatch) otherOrder = ['Other', orderMatch[1].toUpperCase(), orderMatch[2].toUpperCase()];
    if (/^3\.3\s+Achievements on Training/i.test(line)) continue;
    if (/^(?:No\.\s*of\s*Participants|No\.\s*of\s*Grand Total|Thematic\s*Area(?:\s+.*)?|Courses(?:\s+.*)?|M\s+F\s+T(?:\s+M\s+F\s+T)+)$/i.test(line)) continue;
    if (/^[A-Z]\)\s+/.test(line)) continue;

    const match = line.match(numericPattern);
    if (match) {
      const row = valuesToRow(line, match);
      // Reports vary between "Total (a-g)" and "Total(a-g)". Treat either
      // form as a subtotal so it is never mistaken for a training theme.
      if (/^total(?:\s|\(|$)|^grand total/i.test(row.label)) {
        if (section) section.rows.push(row);
        continue;
      }
      if (!topic || topic.title.toLowerCase() !== row.label.toLowerCase()) makeTopic(row.label);
      topic.rows.push(row);
      continue;
    }

    if (romanHeading(line)) {
      makeSection(line);
      continue;
    }
    if (/^[ivx]+\.\s+/.test(line)) {
      if (!section) makeSection('Clientele groups');
      subsection = { title: line, topics: [] };
      section.topics.push(subsection);
      topic = null;
      continue;
    }
    if (/^[a-z]\)\s+/i.test(line)) {
      if (!section) makeSection('Training topics');
      subsection = { title: line, topics: [] };
      section.topics.push(subsection);
      topic = null;
      continue;
    }
    if (/^(?:Total|Grand Total)(?:\s|$)/i.test(line)) continue;
    if (!section) makeSection('Training topics');
    if (!topic || topic.title.toLowerCase() !== line.toLowerCase()) makeTopic(line);
  }

  const headers = `<thead><tr><th rowspan="2">Theme</th><th rowspan="2">Courses</th><th colspan="3">Other</th><th colspan="3">${otherOrder[1]}</th><th colspan="3">${otherOrder[2]}</th><th colspan="3">Total</th></tr><tr>${Array(4).fill(['Male', 'Female', 'Total']).flat().map(x => `<th>${x}</th>`).join('')}</tr></thead>`;
  const renderRows = rows => `<div class="table-wrap"><table class="training-table extracted-table">${headers}<tbody>${rows.map(r => `<tr class="data-row"><td>${safe(r.label)}</td>${r.values.map(fmt).map(v => `<td>${v}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  const renderTopic = item => `<details class="topic"><summary><span>${safe(item.title)}</span><span class="summary-meta">${fmt(item.rows.reduce((n, r) => n + (r.values[0] || 0), 0))} courses</span></summary><div class="details-body">${item.rows.length ? renderRows(item.rows) : '<p class="empty">No participant figures were reported for this theme.</p>'}</div></details>`;
  const renderNode = node => node.topics ? `<details class="topic-subsection"><summary><span>${safe(node.title)}</span></summary><div class="details-body">${node.topics.map(renderTopic).join('')}</div></details>` : renderTopic(node);
  const rowsFor = node => node.rows
    ? node.rows
    : (node.topics || []).flatMap(rowsFor);
  const root = sections.map(s => {
    const detailRows = s.topics.flatMap(rowsFor);
    // Prefer the report's final subtotal (for example, Total(a-g) for
    // Horticulture). Summing both detail rows and subtotals doubles the data.
    const reportedTotal = s.rows.slice().reverse().find(row => /^total\s*(?:\([^)]*\))?\s*$/i.test(row.label));
    const totals = reportedTotal
      ? reportedTotal.values
      : Array.from({ length: 13 }, (_, i) => detailRows.reduce((n, row) => n + Number(row.values[i] || 0), 0));
    const courseCount = Number(totals[0] || 0);
    const hasValues = totals.some(value => Number(value || 0) !== 0);
    const summaryRows = hasValues ? [{ label: s.title.replace(/^(?:I|II|III|IV|V|VI|VII|VIII|IX|X|XI|XII)\.\s*/, ''), values: totals }] : [];
    return `<details class="topic-section"><summary><span>${safe(s.title)}</span><span class="summary-meta">${fmt(courseCount)} courses</span></summary><div class="details-body">${summaryRows.length ? `<h4 class="area-summary-title">Thematic area total</h4>${renderRows(summaryRows)}` : ''}${s.topics.map(renderNode).join('')}${s.rows.length ? renderRows(s.rows) : ''}</div></details>`;
  }).join('');
  return `<div class="nested-training">${root}</div>`;
}

// Preferred renderer for tables extracted as arrays of cells by pdfplumber.
// It preserves the row and column structure instead of flattening a whole page into text.
function renderExtractedTables(tables, year, sourcePage) {
  if (!Array.isArray(tables) || !tables.length) return '';

  const flatRows = [];
  for (const table of tables) {
    if (!Array.isArray(table)) continue;
    for (const row of table) {
      if (Array.isArray(row) && row.some(cell => String(cell ?? '').trim() !== '')) {
        flatRows.push(row.map(cell => String(cell ?? '').trim()));
      }
    }
  }
  if (!flatRows.length) return '';

  const cellText = row => row.map(x => String(x || '').trim()).filter(Boolean).join(' ').replace(/\s+/g, ' ').trim();
  const isNumeric = value => /^\(?-?[\d,]+(?:\.\d+)?\)?$/.test(String(value || '').trim());
  const isNumericRow = row => {
    const cells = row.map(x => String(x || '').trim()).filter(Boolean);
    if (cells.length < 2) return false;
    const numeric = cells.filter(isNumeric).length;
    return numeric >= Math.max(1, Math.floor(cells.length * 0.45));
  };
  const isHeader = text => /thematic\s*area|no\.?\s*of\s*courses|no\.?\s*of\s*participants|grand\s*total|participants/i.test(text);
  const isSectionHeading = text => /^(?:[IVX]+\.\s*)?(?:crop production|horticulture|soil health|livestock production|plant protection|extension activities|other activities|natural resource management|farm mechanization|home science|agricultural extension|seed production|fisheries|post harvest technology)/i.test(text);
  const isSubheading = text => /^(?:[a-z]\)|[a-z]\.|[ivx]+\.)\s*/i.test(text) || /^(?:vegetable crops|fruits|flowers|spices|plantation crops|animal health|dairy management|poultry|fodder|soil fertility management|integrated water management)$/i.test(text);
  const looksLikeColumnLabels = text => /^(?:courses?\s+)?(?:other\s+)?(?:st\s+)?(?:sc\s+)?(?:m\s*f\s*t\s*){2,}$/i.test(text.replace(/\s+/g, ' ').trim());

  // Keep the original table layout and all row values. Infer headings only from
  // the extracted text; do not manufacture numeric data.
  let columnHeaders = [];
  const roots = [];
  let currentRoot = null;
  let currentSection = null;
  let currentSubsection = null;
  let tableHeadingSeen = false;

  const ensureRoot = () => {
    if (!currentRoot) {
      currentRoot = { title: 'Training topics', sections: [] };
      roots.push(currentRoot);
    }
    return currentRoot;
  };
  const ensureSection = title => {
    const root = ensureRoot();
    currentSection = { title, rows: [], subsections: [] };
    root.sections.push(currentSection);
    currentSubsection = null;
  };
  const ensureSubsection = title => {
    if (!currentSection) ensureSection('Training topics');
    currentSubsection = { title, rows: [] };
    currentSection.subsections.push(currentSubsection);
  };
  const addRow = row => {
    if (!currentSection) ensureSection('Training topics');
    const target = currentSubsection || currentSection;
    target.rows.push(row);
  };

  for (const row of flatRows) {
    const text = cellText(row);
    if (!text) continue;

    if (!tableHeadingSeen && isHeader(text)) {
      columnHeaders.push(row);
      tableHeadingSeen = true;
      continue;
    }
    if (looksLikeColumnLabels(text) && !isNumericRow(row)) {
      columnHeaders.push(row);
      continue;
    }

    const nonempty = row.map(v => String(v || '').trim()).filter(Boolean);
    const label = nonempty[0] || text;
    const hasValues = isNumericRow(row);

    // Single-cell rows and mostly blank rows commonly represent topic headings.
    const sparse = nonempty.length <= 1;
    if (!hasValues && sparse && isSectionHeading(label)) {
      ensureSection(label);
      continue;
    }
    if (!hasValues && sparse && isSubheading(label)) {
      ensureSubsection(label);
      continue;
    }
    if (!hasValues && sparse && /^(?:total(?:\s*\([^)]*\))?|grand total)$/i.test(label)) {
      addRow(row);
      continue;
    }
    if (!hasValues && sparse) {
      // A topic name such as "Weed Management" is a thematic-area row.
      addRow(row);
      continue;
    }
    addRow(row);
  }

  const renderDataRow = row => {
    const values = row.map(v => String(v || '').trim());
    const cells = values.map(v => `<td>${safe(v || '—')}</td>`).join('');
    return `<tr class="${isNumericRow(row) ? 'data-row' : 'theme-row'}">${cells}</tr>`;
  };
  const renderRows = rows => {
    if (!rows || !rows.length) return '<p class="empty">No rows extracted under this topic.</p>';
    const count = rows.filter(isNumericRow).length;
    return `<div class="table-wrap"><table class="training-table extracted-table"><tbody>${rows.map(renderDataRow).join('')}</tbody></table></div>`;
  };
  const renderTopic = topic => {
    const count = topic.rows.filter(isNumericRow).length;
    return `<details class="topic"><summary><span>${safe(topic.title)}</span><span class="summary-meta">${count} data row${count === 1 ? '' : 's'}</span></summary><div class="details-body">${renderRows(topic.rows)}</div></details>`;
  };
  const renderSection = section => {
    const count = section.rows.filter(isNumericRow).length + section.subsections.reduce((n, s) => n + s.rows.filter(isNumericRow).length, 0);
    const body = [
      section.rows.length ? renderRows(section.rows) : '',
      section.subsections.map(renderTopic).join('')
    ].join('');
    return `<details class="topic-section"><summary><span>${safe(section.title)}</span><span class="summary-meta">${count} data row${count === 1 ? '' : 's'}</span></summary><div class="details-body">${body || '<p class="empty">No rows extracted under this section.</p>'}</div></details>`;
  };
  const rootHtml = roots.map(root => `<details class="topic-root"><summary><span>${safe(root.title)}</span><span class="summary-meta">${root.sections.length} section${root.sections.length === 1 ? '' : 's'}</span></summary><div class="details-body">${root.sections.map(renderSection).join('')}</div></details>`).join('');
  const headersHtml = columnHeaders.length ? `<details class="source-headers"><summary>Original table column headings</summary><div class="details-body">${renderRows(columnHeaders)}</div></details>` : '';
  return `<div class="nested-training">${rootHtml}${headersHtml}<p class="source-caption">Source: Nadia KVK Annual Report ${safe(year || '')}, PDF page ${safe(sourcePage || '')}. Rows are grouped by inferred topic headings from the extracted PDF table. Verify heading placement and figures against the original PDF.</p></div>`;
}

function renderPageContent(section) {
  if (Array.isArray(section.tables) && section.tables.length) {
    return renderExtractedTables(section.tables, Number($('yearSelect').value), section.pdf_page);
  }
  // Older extracted JSON may not contain tables yet. Keep the existing numeric-row
  // formatter as a fallback until the PDF extraction script is rerun.
  return renderLegacyLines(section.lines || []);
}

function renderHistory() {
  const year = Number($('yearSelect').value);
  const q = $('search').value.trim().toLowerCase();
  const report = reports.find(x => Number(x.year) === year);
  if (!report) {
    $('historicalData').innerHTML = '<p class="empty">No report available for this year.</p>';
    return;
  }

  // Filter matching source sections, then combine all pages belonging to the
  // same report heading. PDF pages are retained as provenance, not as dropdowns.
  const filtered = (report.sections || []).map(section => {
    const tableText = (section.tables || []).flat(2).map(cell => String(cell ?? '')).join(' ');
    const lineText = (section.lines || []).join(' ');
    return { ...section, searchableText: `${lineText} ${tableText}`.toLowerCase() };
  }).filter(section => {
    // Keep sections 3.3.A-I. Later report sections such as Extension
    // Activities, literature, HRD, and financial totals do not belong here.
    const isTrainingDetail = /^[A-I]\)/i.test(String(section.group || '').trim());
    return isTrainingDetail && (!q || section.searchableText.includes(q));
  });

  const groups = [];
  for (const section of filtered) {
    const groupName = section.group || 'Training tables';
    let group = groups.find(item => item.name === groupName);
    if (!group) {
      group = { name: groupName, pages: [] };
      groups.push(group);
    }
    group.pages.push(section);
  }

  const renderGroupContent = group => {
    const pages = group.pages;
    const pageNumbers = pages.map(p => Number(p.pdf_page)).filter(Number.isFinite);
    const pageLabel = pageNumbers.length
      ? [...new Set(pageNumbers)].sort((a, b) => a - b).join(', ')
      : 'not recorded';
    const tables = pages.flatMap(page => Array.isArray(page.tables) ? page.tables : []);
    const lines = pages.flatMap(page => Array.isArray(page.lines) ? page.lines : []);
    let content = '';
    if (tables.length) {
      content = renderExtractedTables(tables, year, pageLabel);
    } else if (lines.length) {
      content = renderLegacyTraining(lines, group.name, year, pageLabel);
    } else {
      content = '<p class="empty">No readable table rows were extracted for this section.</p>';
    }
    return `${content}<p class="source-caption">Source: Nadia KVK Annual Report ${year}, PDF page${pageNumbers.length === 1 ? '' : 's'} ${safe(pageLabel)}. Pages are combined under this report section so you can browse topics instead of opening each page separately. Verify merged headings and totals against the original PDF.</p>`;
  };

  const findGroup = letter => groups.find(group => new RegExp(`^${letter}\\)`, 'i').test(group.name));
  const pageCountFor = items => [...new Set(items.flatMap(item => item.pages.map(page => page.pdf_page)))].length;
  const simpleGroup = (title, group) => group && ({ title, pages: group.pages, content: renderGroupContent(group) });
  const clienteleGroups = letters => letters.map(letter => {
    const group = findGroup(letter);
    return group && simpleGroup(group.name, group);
  }).filter(Boolean);

  const displayGroups = [];
  const onCampus = clienteleGroups(['A', 'B', 'C']);
  if (onCampus.length) displayGroups.push({ title: '3.3.A On-campus', children: onCampus });
  const offCampus = clienteleGroups(['D', 'E', 'F']);
  if (offCampus.length) displayGroups.push({ title: '3.3.D Off-campus', children: offCampus });
  const consolidated = findGroup('G');
  if (consolidated) {
    const clienteles = [];
    let currentClientele = null;
    const clienteleHeading = line => {
      if (/^i\.\s*farmers?\s*(?:&|and)\s*farm\s*women/i.test(line)) return 'i. Farmers and Farm Women';
      if (/^ii\.\s*rural\s*youth/i.test(line)) return 'ii. Rural Youth';
      if (/^iii\.\s*extension\s*personnel/i.test(line)) return 'iii. Extension Personnel';
      return null;
    };
    for (const page of consolidated.pages) {
      for (const raw of page.lines || []) {
        const line = String(raw || '').trim();
        const heading = clienteleHeading(line);
        if (heading) {
          currentClientele = { title: heading, lines: [], pages: [] };
          clienteles.push(currentClientele);
          continue;
        }
        if (/^Please furnish the details of training programmes as Annexure/i.test(line)) {
          currentClientele = null;
          continue;
        }
        if (currentClientele) {
          currentClientele.lines.push(line);
          if (!currentClientele.pages.includes(page)) currentClientele.pages.push(page);
        }
      }
    }
    const clientItems = clienteles.filter(item => item.lines.length).map(item => {
      const sourcePageNumbers = item.pages.map(page => Number(page.pdf_page)).filter(Number.isFinite);
      const sourcePageLabel = sourcePageNumbers.length ? [...new Set(sourcePageNumbers)].join(', ') : 'not recorded';
      const content = renderLegacyTraining(item.lines, item.title, year, sourcePageLabel);
      return {
        title: item.title,
        pages: item.pages,
        content: `${content}<p class="source-caption">Source: Nadia KVK Annual Report ${year}, PDF page${sourcePageNumbers.length === 1 ? '' : 's'} ${safe(sourcePageLabel)}.</p>`
      };
    });
    displayGroups.push(clientItems.length
      ? { title: '3.3.G Consolidated table (On + Off campus)', children: clientItems }
      : simpleGroup('3.3.G Consolidated table (On + Off campus)', consolidated));
  }

  // Existing extracted JSON may label every page after H as vocational. Split
  // the annexure at its I) Sponsored Training heading and stop at section 3.4.
  const vocational = findGroup('H');
  const sponsored = findGroup('I');
  if (vocational || sponsored) {
    const vocationalLines = [];
    const sponsoredLines = [];
    const vocationalPages = [];
    const sponsoredPages = [];
    let mode = 'vocational';
    let ended = false;
    const annexPages = [...(vocational?.pages || []), ...(sponsored?.pages || [])]
      .sort((a, b) => Number(a.pdf_page) - Number(b.pdf_page));
    for (const page of annexPages) {
      if (/^I\)/i.test(String(page.group || '').trim())) mode = 'sponsored';
      let hasVocational = false;
      let hasSponsored = false;
      for (const raw of page.lines || []) {
        const line = String(raw || '').trim();
        if (/^3\.4(?:\.|\s).*Extension Activities/i.test(line)) { ended = true; break; }
        if (/^I\)\s*Sponsored Training/i.test(line)) { mode = 'sponsored'; continue; }
        if (mode === 'sponsored') {
          sponsoredLines.push(line);
          hasSponsored = true;
        } else {
          vocationalLines.push(line);
          hasVocational = true;
        }
      }
      if (hasVocational) vocationalPages.push(page);
      if (hasSponsored) sponsoredPages.push(page);
      if (ended) break;
    }
    const renderAnnexureChild = (title, lines, pages, sourceGroup) => {
      if (!lines.length && sourceGroup) return simpleGroup(title, sourceGroup);
      if (!lines.length) return null;
      const pageNums = [...new Set(pages.map(page => Number(page.pdf_page)).filter(Number.isFinite))];
      const pageLabel = pageNums.length ? pageNums.join(', ') : 'not recorded';
      const content = renderLegacyTraining(lines, title, year, pageLabel);
      return { title, pages, content: `${content}<p class="source-caption">Source: Nadia KVK Annual Report ${year}, PDF page${pageNums.length === 1 ? '' : 's'} ${safe(pageLabel)}.</p>` };
    };
    const annexureChildren = [
      renderAnnexureChild('H) Vocational training', vocationalLines, vocationalPages, vocational),
      renderAnnexureChild('I) Sponsored training', sponsoredLines, sponsoredPages, sponsored)
    ].filter(Boolean);
    if (annexureChildren.length) displayGroups.push({ title: 'Annexure (Training Details)', children: annexureChildren });
  }

  const renderDisplayGroup = group => {
    if (group.children) {
      const pages = pageCountFor(group.children);
      return `<details class="group"><summary><span>${safe(group.title)}</span><span class="summary-meta">${pages} source page${pages === 1 ? '' : 's'}</span></summary><div class="details-body">${group.children.map(renderDisplayGroup).join('')}</div></details>`;
    }
    const pages = pageCountFor([group]);
    return `<details class="group"><summary><span>${safe(group.title)}</span><span class="summary-meta">${pages} source page${pages === 1 ? '' : 's'}</span></summary><div class="details-body">${group.content}</div></details>`;
  };

  $('historicalData').innerHTML = displayGroups.length
    ? displayGroups.map(renderDisplayGroup).join('')
    : '<p class="empty">No matching training data found. Try a shorter search or clear the search field.</p>';
}

function renderCurrent() {
  $('recordCount').textContent = currentRecords.length;
  $('participantCount').textContent = fmt(currentRecords.reduce((n, r) => n + Number(r.total || 0), 0));
  renderCurrentExplorer();
  $('currentRecords').innerHTML = currentRecords.length
    ? currentRecords.slice().reverse().map(r => `<div class="record"><strong>${safe(r.title)}</strong><small>${safe(r.date)} · ${safe(r.discipline)} · ${safe(r.mode)} · ${fmt(r.total)} participants</small><br><small>Male ${fmt(r.male)} · Female ${fmt(r.female)} · SC ${fmt(r.sc)} · ST ${fmt(r.st)}</small><br><button class="delete" onclick="removeRecord(${Number(r.id)})">Delete</button></div>`).join('')
    : '<p class="empty">No current-year records entered yet.</p>';
}

function renderCurrentExplorer() {
  const target = $('currentYearExplorer');
  if (!target) return;
  if (!currentRecords.length) {
    target.innerHTML = '<p class="empty">No current-year courses have been saved yet. Add a course below to see it here.</p>';
    return;
  }

  const aggregate = rows => rows.reduce((sum, row) => ({
    courses: sum.courses + 1,
    male: sum.male + Number(row.male || 0),
    female: sum.female + Number(row.female || 0),
    total: sum.total + Number(row.total || 0),
    sc: sum.sc + Number(row.sc || 0),
    st: sum.st + Number(row.st || 0)
  }), { courses: 0, male: 0, female: 0, total: 0, sc: 0, st: 0 });
  const table = (label, rows) => {
    const totals = aggregate(rows);
    return `<div class="table-wrap"><table class="training-table extracted-table current-training-table"><thead><tr><th>Course / theme</th><th>Courses</th><th>Male</th><th>Female</th><th>Total</th><th>SC</th><th>ST</th></tr></thead><tbody><tr class="data-row"><td>${safe(label)}</td><td>${fmt(totals.courses)}</td><td>${fmt(totals.male)}</td><td>${fmt(totals.female)}</td><td>${fmt(totals.total)}</td><td>${fmt(totals.sc)}</td><td>${fmt(totals.st)}</td></tr></tbody></table></div>`;
  };
  const unique = (rows, getter) => [...new Set(rows.map(row => String(getter(row) || '').trim()).filter(Boolean))];
  const modes = ['On-campus', 'Off-campus', 'Online'];
  const normalizeMode = value => modes.find(mode => mode.toLowerCase() === String(value || '').trim().toLowerCase()) || 'Other mode';
  const normalizeClientele = value => {
    const normalized = String(value || 'Other').trim();
    if (/farmers?\s*&\s*farm women/i.test(normalized)) return 'Farmers and farm women';
    if (/rural youth/i.test(normalized)) return 'Rural Youth';
    if (/extension personnel/i.test(normalized)) return 'Extension Personnel';
    return normalized;
  };
  const renderDiscipline = (discipline, rows) => {
    const themes = unique(rows, row => row.title).map(title => {
      const themeRows = rows.filter(row => String(row.title || '').trim() === title);
      return `<details class="topic"><summary><span>${safe(title)}</span><span class="summary-meta">${themeRows.length} course${themeRows.length === 1 ? '' : 's'}</span></summary><div class="details-body">${table(title, themeRows)}<div class="table-wrap current-record-table"><table class="training-table extracted-table"><thead><tr><th>Date</th><th>Venue</th><th>Male</th><th>Female</th><th>Total</th><th>SC</th><th>ST</th></tr></thead><tbody>${themeRows.map(row => `<tr class="data-row"><td>${safe(row.date || '—')}</td><td>${safe(row.venue || '—')}</td><td>${fmt(row.male)}</td><td>${fmt(row.female)}</td><td>${fmt(row.total)}</td><td>${fmt(row.sc)}</td><td>${fmt(row.st)}</td></tr>`).join('')}</tbody></table></div></div></details>`;
    }).join('');
    return `<details class="topic-section"><summary><span>${safe(discipline)}</span><span class="summary-meta">${fmt(aggregate(rows).courses)} courses</span></summary><div class="details-body"><h4 class="area-summary-title">Thematic area total</h4>${table(discipline, rows)}${themes}</div></details>`;
  };
  target.innerHTML = modes.concat(unique(currentRecords.filter(row => !modes.includes(normalizeMode(row.mode))), () => 'Other mode'))
    .filter(mode => mode === 'Other mode' ? currentRecords.some(row => normalizeMode(row.mode) === mode) : currentRecords.some(row => normalizeMode(row.mode) === mode))
    .map(mode => {
      const modeRows = currentRecords.filter(row => normalizeMode(row.mode) === mode);
      const clienteles = unique(modeRows, row => normalizeClientele(row.clientele));
      const children = clienteles.map(clientele => {
        const clienteleRows = modeRows.filter(row => normalizeClientele(row.clientele) === clientele);
        const disciplines = unique(clienteleRows, row => row.discipline).map(discipline => {
          const rows = clienteleRows.filter(row => String(row.discipline || '').trim() === discipline);
          return renderDiscipline(discipline, rows);
        }).join('');
        return `<details class="topic-section"><summary><span>${safe(clientele)}</span><span class="summary-meta">${fmt(aggregate(clienteleRows).courses)} courses</span></summary><div class="details-body">${disciplines}</div></details>`;
      }).join('');
      return `<details class="group"><summary><span>${safe(mode)}</span><span class="summary-meta">${fmt(aggregate(modeRows).courses)} courses</span></summary><div class="details-body">${children}</div></details>`;
    }).join('');
}

$('yearSelect').addEventListener('change', renderHistory);
$('search').addEventListener('input', renderHistory);
$('expandAll').addEventListener('click', () => document.querySelectorAll('#historicalData details').forEach(d => d.open = true));
$('collapseAll').addEventListener('click', () => document.querySelectorAll('#historicalData details').forEach(d => d.open = false));

['male', 'female'].forEach(id => $(id).addEventListener('input', () => {
  $('total').value = (+$('male').value || 0) + (+$('female').value || 0);
}));

$('trainingForm').addEventListener('submit', async e => {
  e.preventDefault();
  $('validation').textContent = '';
  const row = {};
  ['date', 'discipline', 'title', 'clientele', 'mode', 'venue', 'duration', 'male', 'female', 'total', 'sc', 'st'].forEach(k => row[k] = $(k).value);
  for (const k of ['duration', 'male', 'female', 'total', 'sc', 'st']) row[k] = Number(row[k] || 0);
  if (row.male + row.female !== row.total) {
    $('validation').textContent = 'Male + female participants must equal total participants.';
    return;
  }
  if (row.sc + row.st > row.total) {
    $('validation').textContent = 'SC + ST cannot exceed total. Confirm whether the categories overlap in the source data.';
    return;
  }
  const response = await fetch('/api/current-records', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(row)
  });
  const data = await response.json();
  if (!response.ok) {
    $('validation').textContent = data.error || 'Could not save record.';
    return;
  }
  currentRecords.push(data);
  e.target.reset();
  $('duration').value = 1;
  ['male', 'female', 'total', 'sc', 'st'].forEach(k => $(k).value = 0);
  $('validation').textContent = 'Training record saved.';
  renderCurrent();
});

async function removeRecord(id) {
  if (!confirm('Delete this current-year record?')) return;
  const response = await fetch(`/api/current-records/${id}`, { method: 'DELETE' });
  if (response.ok) {
    currentRecords = currentRecords.filter(r => r.id !== id);
    renderCurrent();
  }
}

$('exportHistory').addEventListener('click', () => {
  const rows = [['Year', 'Section', 'PDF page', 'Extracted content']];
  for (const report of reports) {
    for (const section of report.sections || []) {
      for (const line of section.lines || []) rows.push([report.year, section.group, section.pdf_page, line]);
      for (const table of section.tables || []) {
        for (const row of table) rows.push([report.year, section.group, section.pdf_page, row.join(' | ')]);
      }
    }
  }
  const csv = rows.map(row => row.map(value => '"' + String(value).replace(/"/g, '""') + '"').join(',')).join('\n');
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8;' }));
  link.download = 'kvk-historical-training-data.csv';
  link.click();
  URL.revokeObjectURL(link.href);
});

init();
