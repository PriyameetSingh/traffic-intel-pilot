// Stage a read-only private presentation from a completed production build.
// Nothing is published. Keep the output outside both public/ and the repository index.
import { copyFile, mkdir, mkdtemp, readFile, readdir, stat, writeFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { kanpurConfig } from '../src/config/cities/kanpur.config.js';

const dist = fileURLToPath(new URL('../dist/',import.meta.url));
const parent = fileURLToPath(new URL('../../local-captures/',import.meta.url));
const files = new Set(['index.html','favicon.svg','shared/aos.css','data/traffic/sites.json',
  'data/traffic/allenganj/flows.json', 'data/traffic/iitk-gate/crossing.json',
  'data/traffic/allenganj/crossings/ALLENGANJ_BOX1.json']);
const json = async path => JSON.parse(await readFile(join(dist,path),'utf8'));
for (const name of await readdir(join(dist,'assets'))) {
  if (/\.(js|css|woff2|svg)$/.test(name)) files.add('assets/'+name);
}
for (const {url} of kanpurConfig.layers) files.add(url);
for (const name of ['ideal-demo','city-routes','vehicle-routes']) files.add('data/simulation/kanpur-'+name+'.json');
const base = 'data/kanpur/tiles/';
const {tiles} = await json(base+'manifest.json');
for (const tile of tiles) {
  for (const {url,byteSize} of Object.values(tile.tiers)) {
    if (!/^(full|medium|coarse)\/-?\d+_-?\d+\.bin$/.test(url)) throw Error('Unexpected tile name');
    if ((await stat(join(dist,base,url))).size !== byteSize) throw Error('Invalid tile size '+url);
    files.add(base+url);
  }
}
const manifests = new Map();
for (const id of ['allenganj','iitk-gate']) {
  const folder = 'data/traffic/'+id+'/';
  const path = folder+'manifest.json';
  const manifest = await json(path);
  if (id === 'iitk-gate') manifest.runs = manifest.runs.filter(run => run.camera === 'IIT GATE TIRAHA _BOX2');
  if (!manifest.runs.length) throw Error('Missing runs for '+id);
  for (const run of manifest.runs) {
    if (!/^runs\/[\w-]+\.json$/.test(run.url) || !/^media\/[\w-]+\.mp4$/.test(run.media_url))
      throw Error('Unexpected replay asset');
    files.add(folder+run.url);
    files.add(folder+run.media_url);
  }
  manifests.set(path,manifest);
}
const videos = [...files].filter(name => name.endsWith('.mp4'));
if (videos.length !== 4) throw Error('Review changed recording inventory before staging');
let bytes = 0;
for (const path of files) {
  const file = await stat(join(dist,path));
  if (!file.isFile() || !file.size) throw Error('Empty asset '+path);
  bytes += file.size;
}
await mkdir(parent,{recursive:true});
const output = await mkdtemp(join(parent,'kanpur-private-'));
for (const path of files) {
  const target = join(output,path);
  await mkdir(dirname(target),{recursive:true});
  await copyFile(join(dist,path),target);
}
for (const [path,manifest] of manifests) await writeFile(join(output,path), JSON.stringify(manifest));
console.log('Private staging complete. Contains four recorded videos and camera locations.');
console.log(output, files.size+manifests.size, 'files,', (bytes/1e9).toFixed(2),'GB');
