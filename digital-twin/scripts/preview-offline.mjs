// Run the staged presentation on this laptop, with no installation or network calls.
import { preview } from 'vite';
import { fileURLToPath } from 'node:url';
import { existsSync } from 'node:fs';
import { join } from 'node:path';

const outDir = fileURLToPath(new URL('../../local-captures/kanpur-offline-tour/',import.meta.url));
for (const file of ['index.html','data/kanpur/tiles/manifest.json','data/traffic/allenganj/manifest.json',
  'data/traffic/iitk-gate/manifest.json','data/simulation/kanpur-ideal-demo.json']) {
  if (!existsSync(join(outDir,file))) throw Error('Offline presentation missing '+file);
}
const server = await preview({
  configFile:false, build:{outDir},
  preview:{host:'127.0.0.1',port:4198,strictPort:true,open:'/?demo=1',cors:false},
});
server.printUrls();
console.log('Private recordings on this computer. Keep this window open. Press Ctrl+C to stop.');
