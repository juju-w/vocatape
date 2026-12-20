import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {parseBooks} from '../src/catalog.js'
import {answerIPA,expandedPhrase,lookup,referencePart,referencePair,savedEntry,validDictionaryPart,withSavedEntries} from '../src/dictionary.js'
import {repairTerm,speechText} from '../src/extended-audio.js'
import {tasks} from '../src/tasks.js'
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
  const previous=createHash('sha256')
  const added={both:0,gb:0,us:0,cmu:0}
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
      if(pair.audio||pair.checked||pair.cmu){
        const reading=referencePair(refs,k)
        const slot=reading.gb&&reading.us?'both':reading.gb?'gb':'us'
        if(pair.audio){
          assert.ok(reading.fromAudio&&!repairTerm(k),k)
          previous.update(JSON.stringify([k,pair]))
          audio[slot]++
        }else if(pair.cmu){
          assert.ok(reading.cmu&&slot==='us'&&!repairTerm(k),k)
          added.cmu++
        }else{
          assert.ok(reading.checked&&repairTerm(k),k)
          added[slot]++
        }
        for(const s of pair.audio||pair.checked||pair.cmu){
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
  assert.equal(previous.digest('hex'),'d98e8c1768f8f162639921e7fac56c8eae56a39cee3fddf2e5bade9edec68ddf')
  assert.deepEqual({original,blank,phrases,singles,composed},{original:203077,blank:48514,phrases:171483,singles:4007,composed:38983})
  assert.deepEqual(added,{both:4832,gb:10,us:42,cmu:2230})
  assert.deepEqual(audio,{both:252329,gb:10236,us:14173})
  assert.equal(allPhrases,363441)
  assert.equal(allPhrases-missingPhrases,354652)
  for(const t of components)assert.ok(available.has(t),t)
  for(const k of ['x-axis','xylophone','sedona','aldi','neet','inter virum et uxorem','live on air','authorization to use']){
    assert.equal(referencePair(get('ipa-'+k[0]),k),undefined)
  }
})

test('dictionary phrases use the full spoken answer without changing sync keys or user marks',()=>{
  const w=lookup(get('s'),'share sth with sb')
  assert.equal(w.spelling,'share something with somebody')
  assert.equal(tasks.spell.prepare(w),w.spelling)
  assert.equal(tasks.spell.clean(w,'sharesomethingwithsomebody'),w.spelling)
  assert.equal(tasks.spell.assess(w,w.spelling).ok,true)
  assert.equal(speechText(w),w.spelling)
  assert.equal(savedEntry(w).entry[0],'share sth with sb')
  const saved={type:'mark',mode:'spell',word:w.id,...savedEntry(w)}
  const restored=withSavedEntries({entries:{}},[saved]).entries[w.id]
  assert.equal(restored.spelling,w.spelling)
  assert.equal(restored.id,'lex:share sth with sb')
  assert.equal(expandedPhrase("for sb.'s account"),"for somebody's account")
  assert.equal(expandedPhrase('acquit sb.of a crime'),'acquit somebody of a crime')
  for(const word of ['sb','smb','sth','passbook','burn sth into...'])assert.equal(expandedPhrase(word),word)
  assert.equal(speechText({en:'IQ'}),'I Q')
  assert.equal(referencePair({x:{cmu:['bad','bad']}},'x'),undefined)
  assert.equal(referencePair({x:{audio:['a','b'],checked:['a','b']}},'x'),undefined)
})

test('re-recordings fix letter names and distinguish readings by context',()=>{
  const read=k=>referencePair(get('ipa-'+k[0]),k)
  assert.deepEqual(read('iq'),{gb:'/aɪ kjuː/',us:'/aɪ kjuː/',checked:true})
  assert.equal(read('ielts').gb,'/ˈaɪelts/')
  assert.equal(read('a-level').us,'/ˈeɪ ˌlevəl/')
  assert.deepEqual(read('e.g.'),{gb:'',us:'/iː dʒiː/',checked:true})
  assert.equal(read('read-only memory').us,'/riːd ˈoʊnli ˈmɛməri/')
  assert.match(read('a hit at sb').gb,/sʌmbɒdi/)
  assert.match(read('a natural for sth').us,/sʌmθɪŋ/)
  assert.match(read('put the wind up sb').gb,/wɪnd/)
  assert.match(read('to wind up').gb,/waɪnd/)
  assert.match(read('lead sb astray').gb,/liːd/)
  assert.match(read('lead-free gasoline').us,/lɛd/)
  assert.deepEqual(read('hallward'),{gb:'',us:'/ˈhɔːlwərd/',cmu:true})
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
