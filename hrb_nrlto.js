// Morning run: HRB shortcut 300 "Non runner since last run" (the list behind the workbook's NR LTO tab).
// Run on any signed-in horseracebase.com page, then read the page text and save HRB_NRLTO..END
// to output/presets/<date>_nr_lto.txt. FAILED means the list was not read (e.g. logged out).
const t = await fetch('/shortcuts.php?shortcut=300').then(r => r.text());
const d = new DOMParser().parseFromString(t, 'text/html');
const hdr = [...d.querySelectorAll('tr')].filter(r => r.cells.length > 8 && [...r.cells].some(c => c.textContent.trim() === 'Horse')).pop();
const out = [hdr ? 'HRB_NRLTO' : 'FAILED'];
if (hdr) {
  [...d.querySelectorAll('tr')].filter(r => r.cells.length === hdr.cells.length && r.querySelector('a[href*="horses.php"]'))
    .forEach(r => out.push([0, 1, 7].map(i => r.cells[i].textContent.replace(/\s+/g, ' ').trim()).join('~')));   // time, track, horse
  out.push('END');
}
document.title = 'TOEXPORT';
document.body.innerHTML = '<pre id="x"></pre>';
document.getElementById('x').textContent = out.join('\n');
out.length + ' lines'
