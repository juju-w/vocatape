import {useEffect,useState} from 'react'
import {dictionaryPart,referencePart,referencePair} from './dictionary.js'

const empty={}
export function usePart(key,delay=0){
  const [loaded,setLoaded]=useState(null)
  const [attempt,retry]=useState(0)
  // The previous service worker may answer a deep link while a new
  // release is installing. Refresh only the displayed reference shard.
  useEffect(()=>{
    if(!key?.startsWith('ipa-')||!navigator.serviceWorker?.controller)return
    const refresh=()=>retry(n=>n+1)
    navigator.serviceWorker.addEventListener('controllerchange',refresh)
    return ()=>navigator.serviceWorker.removeEventListener('controllerchange',refresh)
  },[key])
  useEffect(()=>{
    if(!key)return
    let live=true
    const timer=setTimeout(()=>dictionaryPart(key)
      .then(data=>{if(live)setLoaded({key,data})})
      .catch(()=>{if(live)setLoaded({key,error:true})}),delay)
    return ()=>{live=false;clearTimeout(timer)}
  },[key,delay,attempt])
  const current=loaded?.key===key?loaded:null
  return {data:current?.data||empty,pending:!!key&&!current,error:current?.error,
    retry:()=>{setLoaded(null);retry(n=>n+1)}}
}

// Keep display references separate from the word stored in a book or answer.
export function usePhonetics(word,extra){
  const key=referencePart(word,extra)
  const refs=usePart(key)
  const generated=key?referencePair(refs.data,extra.en):undefined
  return {ipa:word.phonetic||extra?.phonetic,generated,refs}
}
