import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {parseBooks} from '../src/catalog.js'
import {answerIPA,lookup,referencePart,referencePair,savedEntry,validDictionaryPart} from '../src/dictionary.js'
const get=key=>JSON.parse(readFileSync('public/dictionary/'+key+'.json','utf8'))

test('automatic references never override imported, saved, dictionary or built-in phonetics',()=>{
  const entry=lookup(get('t'),'throat infection')
  assert.equal(referencePart(entry,entry),'ipa-t')
  for(const fields of [{gb:'test'},{us:'test'},{pack:0},{phonetic:'saved'}]){
    assert.equal(referencePart({...entry,...fields},entry),'')
  }
  assert.equal(referencePart(entry,{...entry,phonetic:'original'}),'')
  assert.equal(referencePart(entry,undefined),'')
  assert.deepEqual(referencePair(get('ipa-t'),entry.en),{gb:'/ˈθrəʊt ɪnˈfɛkʃən/',us:'/ˈθroʊt ɪnˈfɛkʃən/'})
  assert.equal(savedEntry(entry).entry[2],'')
  assert.equal(referencePair({x:['a','']},'x'),undefined)
  assert.equal(referencePair({},'constructor'),undefined)
  for(const key of ['ipa-a.json','ipa-a/../x','ipa-Z','ipa-ab','ipa-','ipa-0'])assert.ok(!validDictionaryPart(key))
})

test('all reference pairs fill real blanks and stay separate from source rows',()=>{
  const {entries}=parseBooks(readFileSync('src/books.txt','utf8'))
  const builtin=new Set(Object.values(entries).map(w=>w.en.toLowerCase()))
  let original=0,blank=0,phrases=0,singles=0,composed=0
  const legacy=createHash('sha256')
  const audio={both:0,gb:0,us:0}
  const available=new Set(builtin),components=new Set()
  let allPhrases=Array.from(builtin).filter(k=>k.includes(' ')).length,missingPhrases=0
  for(const letter of 'abcdefghijklmnopqrstuvwxyz'){
    const base=get(letter),part='ipa-'+letter
    assert.ok(validDictionaryPart(part))
    const refs=get(part)
    for(const k of Object.keys(base)){
      if(builtin.has(k))continue
      if(k.includes(' '))allPhrases++
      if(base[k][0]){original++;available.add(k)}
      else if(!Object.hasOwn(refs,k)){
        blank++
        if(k.includes(' '))missingPhrases++
      }
    }
    for(const k of Object.keys(refs).sort()){
      const pair=refs[k]
      assert.ok(!builtin.has(k)&&k.startsWith(letter)&&base[k]?.[0]==='',k)
      if(pair.audio){
        const reading=referencePair(refs,k)
        assert.ok(reading?.fromAudio,k)
        audio[reading.gb&&reading.us?'both':reading.gb?'gb':'us']++
        for(const s of pair.audio){
          if(s===null)continue
          assert.match(s,/^[abdefhijklmnoprstuvwxzɑæɒɔəɛɜɝɡɾðŋʃʒθɪʊʌˈˌː. ]+$/u,k)
          assert.doesNotMatch(s,/^\s|\s$|  |ːː|[ˈˌ][^ˈˌ aeiouɑæɒɔəɛɜɝɪʊʌ]*(?:[ˈˌ ]|$)/u,k)
        }
        continue
      }
      legacy.update(JSON.stringify([k,pair]))
      if(pair.parts){
        assert.ok(referencePair(refs,k)?.composed&&k.includes(' '),k)
        assert.ok(pair.parts.every(s=>/^[\p{Ll}\p{Lm} ]+$/u.test(s)&&s.split(' ').length>=k.split(' ').length),k)
        for(const t of k.split(' '))components.add(t)
        composed++
        continue
      }
      assert.ok(/^[a-z]+( [a-z]+){0,5}$/.test(k)&&pair.length===2&&referencePair(refs,k),k)
      assert.ok(pair.every(s=>s.includes('ˈ')&&/^[\p{Ll}\p{Lm} ]+$/u.test(s)&&s.split(' ').length===k.split(' ').length),k)
      if(k.includes(' '))phrases++
      else {singles++;available.add(k)}
    }
  }
  assert.equal(legacy.digest('hex'),'8e17d604a3c1db203688c2783a6e67715d1add6b955192340b15e408013697b7')
  assert.deepEqual({original,blank,phrases,singles,composed},{original:203077,blank:55628,phrases:171483,singles:4007,composed:38983})
  assert.deepEqual(audio,{both:252329,gb:10236,us:14173})
  assert.equal(allPhrases,363441)
  assert.equal(allPhrases-missingPhrases,349871)
  for(const t of components)assert.ok(available.has(t),t)
  for(const k of ['x-axis','xylophone','sedona','aldi','neet','inter virum et uxorem','e.g.','live on air','authorization to use','iq','a-level','a hit at sb','a natural for sth']){
    assert.equal(referencePair(get('ipa-'+k[0]),k),undefined)
  }
})

test('screened voice references follow the played accent and never persist in a saved answer',()=>{
  const read=k=>referencePair(get('ipa-'+k[0]),k)
  assert.deepEqual(read('check-in'),{gb:'/ˈtʃek.ɪn/',us:'/ˈtʃek.ɪn/',fromAudio:true})
  assert.equal(read('heat-absorbing').gb,'/hiːt əbˈsɔːbɪŋ/')
  assert.equal(read('wideband communication system').gb,'/ˈwaɪdˌbænd kəˌmjuːnɪˈkeɪʃən ˈsɪstəm/')
  assert.equal(read('air-conditioning').us,'/ˈɛrkənˌdɪʃənɪŋ/')
  const word=lookup(get('s'),'sdk'),ref=read('sdk')
  assert.deepEqual(ref,{gb:'',us:'/ɛs diː keɪ/',fromAudio:true})
  assert.equal(answerIPA(word,'us','',ref),'自动标注 /ɛs diː keɪ/')
  assert.equal(answerIPA(word,'gb','',ref),'')
  assert.equal(answerIPA(word,'us','saved',ref),'参考 /saved/')
  assert.equal(answerIPA({us:'user'},'us','',ref),'user')
  assert.equal(answerIPA({gb:'user'},'us','',ref),'')
  assert.equal(savedEntry(word).entry[2],'')
  assert.equal(read('kfc').us,'')
  for(const audio of [null,[null,null],['a'],['','a'],['a',false],['a','b','c']]){
    assert.equal(referencePair({x:{audio}},'x'),undefined)
  }
})

test('phrase assembly resolves contrasting readings and reduces unstressed words',()=>{
  const phrase=k=>referencePair(get('ipa-'+k[0]),k)
  assert.deepEqual(phrase('lead pipe'),{gb:'/led paɪp/',us:'/led paɪp/',composed:true})
  assert.equal(phrase('lead role').us,'/liːd roʊl/')
  assert.equal(phrase('lead poisoning').gb,'/led ˈpɔɪzənɪŋ/')
  assert.equal(phrase('wind tunnel').us,'/wɪnd ˈtʌnəl/')
  assert.equal(phrase('wind up').gb,'/waɪnd ʌp/')
  assert.equal(phrase('live on').gb,'/lɪv ɒn/')
  assert.equal(phrase('live broadcast').us,'/laɪv ˈbrɔːdkæst/')
  assert.equal(phrase('get out of the way').gb,'/ɡet aʊt əv ðə weɪ/')
  assert.equal(phrase('bank of england').gb,'/bæŋk əv ˈɪŋɡlənd/')
  assert.equal(phrase('insurance company').gb,'/ɪnˈʃʊərəns ˈkʌmpəni/')
  assert.equal(phrase('family reunion').us,'/ˈfæməli ˌriːˈjuːniən/')
  assert.equal(referencePair({x:{parts:['x']}},'x'),undefined)
})
