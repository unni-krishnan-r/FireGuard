// Build the existing viewer only from its allowlisted public web settings.
import {readFile} from 'node:fs/promises'
import {join} from 'node:path'
import {build,preview} from 'vite'

const origin='http://127.0.0.1:8443'
const outDir='detection-engine/generated/wireless-web'
const file=join(process.env.LOCALAPPDATA,'FireGuard','private','viewer.json')
process.env.FIREGUARD_VIEWER_ORIGIN=origin
process.env.FIREGUARD_VIEWER_JSON=await readFile(file,'utf8')
await build({build:{outDir}})
delete process.env.FIREGUARD_VIEWER_JSON
const server=await preview({build:{outDir},preview:{host:'127.0.0.1',port:8443,strictPort:true,
  open:'/?mode=operational'}})
server.printUrls()
console.log(origin+'/?mode=operational')
