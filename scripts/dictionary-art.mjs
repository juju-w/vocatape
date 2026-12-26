// Build only from the reviewed snapshot in Git. Never scan the local render queue.
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {readFileSync,readdirSync} from 'node:fs'
import {fileURLToPath} from 'node:url'
import {join} from 'node:path'
import sharp from 'sharp'

const root=fileURLToPath(new URL('../data/vocatape/',import.meta.url))
const digest=bytes=>createHash('sha256').update(bytes).digest('hex')
const sha256=/^[a-f0-9]{64}$/

// Each selection binds its reviewed originals to their exact sense and WebP.
export function validateReviews({formatVersion,reviews,images}){
  assert.equal(formatVersion,2)
  const groups=new Map(Object.keys(reviews).map(key=>[key,[]]))
  assert.ok(groups.size)
  const originals=new Map()
  for(const row of images){
    assert.equal(row.grade,'A',row.id)
    assert.ok(groups.has(row.review),'Missing review source: '+row.id)
    if(row.reusedFrom!==undefined){
      const original=originals.get(row.reusedFrom)
      assert.ok(original && !original.reusedFrom && original.id!==row.id,'Missing original: '+row.id)
      assert.equal(row.sha256,original.sha256,row.id)
      assert.equal(row.sourceSha256,original.sha256,row.id)
    }
    if(row.renderKey!==undefined){
      assert.match(row.renderKey,/^vt\d{5}$/)
      assert.match(row.queueSha256,sha256)
    }
    originals.set(row.id,row)
    groups.get(row.review).push(row)
  }
  for(const [key,rows] of groups){
    const source=reviews[key]
    assert.ok(['gpt-6.1-terra','codex-visual-review'].includes(source.reviewer),key)
    assert.match(source.queueSha256,sha256)
    if(source.reviewer==='codex-visual-review')assert.match(source.reviewSha256,sha256)
    assert.ok(rows.length>0&&rows.length===source.approved,key)
    assert.equal(digest(JSON.stringify(rows)),source.selectionSha256,key)
  }
}

export async function buildArt(entries,folder=join(root,'art')){
  const snapshot=JSON.parse(readFileSync(join(folder,'manifest.json')))
  validateReviews(snapshot)
  assert.equal(snapshot.textSha256,digest(readFileSync(join(root,'entries.jsonl'))))
  const byId=new Map(entries.map(entry=>[entry.id,entry]))
  const images=new Map(), files=new Set(), ids=[]
  for(const {id,sense,key,sourceSha256,sha256} of snapshot.images){
    const entry=byId.get(id)
    assert.ok(entry&&Number.isInteger(sense)&&sense>0&&entry.senses[sense-1],id)
    assert.match(sourceSha256,/^[a-f0-9]{64}$/)
    assert.match(key,/^vt\d{5}$/)
    const file=key+'.webp'
    assert.ok(!files.has(file)&&byId.delete(id),id)
    files.add(file)
    const bytes=readFileSync(join(folder,file))
    assert.equal(digest(bytes),sha256,id)
    const meta=await sharp(bytes).metadata()
    assert.ok(meta.format==='webp'&&meta.width===384&&meta.height===384&&!meta.pages,id)
    ids.push(id)
    if(!images.has(entry.pack))images.set(entry.pack,Object.create(null))
    images.get(entry.pack)[id]={sense,image:'data:image/webp;base64,'+bytes.toString('base64')}
  }
  assert.deepEqual(new Set(readdirSync(folder).filter(f=>f.endsWith('.webp'))),files)
  const packs=[]
  for(const [pack,rows] of images){
    const raw=JSON.stringify(rows)+'\n'
    assert.ok(!raw.includes('<')&&Buffer.byteLength(raw)<512*1024,'art-'+pack)
    packs.push(['art-'+pack+'.json',raw])
  }
  return {ids,packs}
}
