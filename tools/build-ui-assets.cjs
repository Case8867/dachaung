// Reuse approved vector assets; the native UI never uses page screenshots.
const fs = require('node:fs/promises');
const path = require('node:path');
async function main() {
  const sourceDir = process.argv[2];
  if (!sourceDir) throw new Error('Pass the directory containing render-miniapp-reference-v2.cjs and lucide-icons.');
  const sharp = require('sharp');
  const { svg, group, loadIcons, assistantMark, artCalendar, serviceIcon } = require(path.join(sourceDir, 'render-miniapp-reference-v2.cjs'));
  const out = path.resolve(__dirname, '../miniprogram/assets/ui');
  await fs.mkdir(out, { recursive: true });
  const icon = await loadIcons();
  const tones = { muted: '#626F78', green: '#13745D', blue: '#447FB7', apricot: '#B96539', gold: '#9B7935', ink: '#2D363B' };
  const names = ['house','clipboard-list','user-round','arrow-left','arrow-right','arrow-up','chevron-right','chevron-down','plus','history','search','x','map-pin','refresh-cw','shield-check','info','check','circle-check','calendar-days','clock','users-round','building-2','folder-heart','alarm-clock','message-circle','notebook-tabs','map-pinned','star','wallet','badge-check','scan-line','qr-code','file-text','stethoscope','hospital','log-out','image','circle-alert','link','eye','eye-off'];
  const available = await fs.readdir(path.join(sourceDir, 'lucide-icons'));
  const aliases = { info: 'circle-alert', clock: 'clock-3', phone: 'message-circle' };
  for (const name of names) {
    const actual = available.includes(name + '.svg') ? name : aliases[name];
    if (!actual || !available.includes(actual + '.svg')) throw new Error('Missing Lucide icon ' + name);
    for (const [tone, color] of Object.entries(tones)) {
      await sharp(Buffer.from(svg(24, 24, icon(actual, 0, 0, 24, color, 1.7)))).resize(72, 72).png().toFile(path.join(out, name + '-' + tone + '.png'));
    }
  }
  await sharp(Buffer.from(svg(64, 64, assistantMark(0, 0, 64)))).resize(192, 192).png().toFile(path.join(out, 'assistant.png'));
  await sharp(Buffer.from(svg(24, 24, icon('star', 0, 0, 24, '#9B7935', 1.7, '#F3D68C')))).resize(108, 108).png().toFile(path.join(out, 'star-filled-gold.png'));
  await sharp(Buffer.from(svg(140, 140, group(-250, -88, 1, artCalendar(icon))))).resize(420, 420).png().toFile(path.join(out, 'booking-calendar.png'));
  const services = [ ['guide','users-round','#13745D','#E4F2E9'], ['hospital','building-2','#447FB7','#E9F1FA'], ['record','folder-heart','#B96539','#FBEDE2'], ['reminder','alarm-clock','#9B7935','#F7F1DF'] ];
  for (const [id, name, color, tint] of services) await sharp(Buffer.from(svg(64, 64, serviceIcon(icon, name, 4, 4, color, tint, 56)))).resize(192, 192).png().toFile(path.join(out, 'service-' + id + '.png'));
  await fs.copyFile(path.resolve(__dirname, '../../docs/miniapp/visual-redesign-2026-11-20/full-suite-v11/LUCIDE-LICENSE.txt'), path.join(out, 'LUCIDE-LICENSE.txt'));
  console.log('Generated native UI PNG assets in ' + out);
}
main().catch(error => { console.error(error); process.exitCode = 1; });
