import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const base = fs.readFileSync(path.join(root, '.impeccable', 'base.css.payload'), 'utf8');
const landing = fs.readFileSync(path.join(root, '.impeccable', 'landing.css.payload'), 'utf8');

fs.writeFileSync(path.join(root, 'css', 'base.css'), base);
fs.writeFileSync(path.join(root, 'css', 'landing.css'), landing);

const b = fs.readFileSync(path.join(root, 'css', 'base.css'), 'utf8');
const l = fs.readFileSync(path.join(root, 'css', 'landing.css'), 'utf8');
console.log(b.includes('accent-pink') ? 'OK base' : 'FAIL base');
console.log(l.includes('hero-wave') ? 'OK landing' : 'FAIL landing');
