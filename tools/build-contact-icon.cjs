const fs = require('node:fs/promises');
const path = require('node:path');
const sharp = require('sharp');
const { Phone } = require('lucide');

async function main() {
  const tones = { muted: '#626F78', green: '#13745D', blue: '#447FB7', apricot: '#B96539', gold: '#9B7935', ink: '#2D363B' };
  const shapes = Phone.map(([tag, attributes]) => '<' + tag + ' ' + Object.entries(attributes).map(([key, value]) => key + '="' + value + '"').join(' ') + '/>').join('');
  const output = path.resolve(__dirname, '../miniprogram/assets/ui');
  await fs.mkdir(output, { recursive: true });
  for (const [tone, color] of Object.entries(tones)) {
    const svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="' + color + '" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">' + shapes + '</svg>';
    await sharp(Buffer.from(svg)).resize(72, 72).png().toFile(path.join(output, 'phone-' + tone + '.png'));
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
