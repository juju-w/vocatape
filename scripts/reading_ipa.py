"""Add readings from the fourth pass without overwriting earlier references."""
from pathlib import Path
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import re
import string
import struct

from voice_ipa import (ROOT, DICT, LETTERS, ACCENTS, AMBIGUOUS, ALPHABET, US_ALPHABET,
                       format_token, dump, load, require, sha)
from phrase_ipa import context

# Only selected terms whose gloss supports spelling out the initials.
INITIALS = set("""iq pdf html css http url sql js png diy dna rna mri cctv atm asap u.s.a. u.k.
ph.d. b.a. mba e.g. cnn eu wto gpa sms gpt ceo cto ngo ux ui tcp ios hq nyc pr gre
i.d. i.q. u.s. u.n.""".split())
SPECIAL = {
    'ielts': ('eye elts', 'ˈaɪɛlts', 'ˈaɪelts'),
    'jpeg': ('jay peg', 'dʒˈeɪpɛɡ', 'ˈdʒeɪpeɡ'),
    'a-level': ('A level', 'ˈeɪ lˌɛvəl', 'ˈeɪ ˌlevəl'),
    'a-levels': ('A levels', 'ˈeɪ lˌɛvəlz', 'ˈeɪ ˌlevəlz'),
    'a-list': ('A list', 'ˈeɪ lˌɪst', 'ˈeɪ ˌlɪst'),
    'a-lister': ('A lister', 'ˈeɪ lˌɪstə', 'ˈeɪ ˌlɪstə'),
    'a-line': ('A line', 'ˈeɪ lˌaɪn', 'ˈeɪ ˌlaɪn'),
    'a-team': ('A team', 'ˈeɪ tˌiːm', 'ˈeɪ ˌtiːm'),
}
SLOT = re.compile(r"\b(sb|sth)\b\.?(?!\.)")
NAMES = dict(zip(string.ascii_lowercase,
    'ˈeɪ bˈiː sˈiː dˈiː ˈiː ˈɛf dʒˈiː ˈeɪtʃ ˈaɪ dʒˈeɪ kˈeɪ ˈɛl ˈɛm ˈɛn ˈəʊ pˈiː kjˈuː ˈɑː ˈɛs tˈiː jˈuː vˈiː dˈʌbəljˌuː ˈɛks wˈaɪ zˈɛd'.split()))
US_NAMES = {**NAMES, 'o':'ˈoʊ', 'r':'ˈɑːɹ', 'z':'zˈiː'}


def previous_blanks():
    entries, seen = {}, set(load(ROOT/'src/lexicon.json'))
    for c in string.ascii_lowercase:
        refs = load(DICT/f'ipa-{c}.json')
        for w,(source,*senses) in load(DICT/f'{c}.json').items():
            if source or w in seen:
                continue
            row = refs.get(w)
            if row is None or isinstance(row, dict) and ('checked' in row or 'cmu' in row):
                entries[w] = ' '.join(senses)
    return entries


def expand(w):
    if ' ' not in w or not SLOT.search(w) or '...' in w:
        return w
    return SLOT.sub(lambda m: ('somebody' if m[1]=='sb' else 'something') +
                    (' ' if w[m.end():m.end()+1].isalpha() else ''), w)


def reading(t, word, gloss):
    """Only disambiguate tokens supported by a sense or known construction."""
    if t=='wind' and 'the wind up' in word:
        return 'wˈɪnd'
    if re.search(r'\bsome(body|thing)\b', word):
        if t=='wind' and word.startswith('wind somebody up'):
            return 'wˈaɪnd'
        if t=='row' and '划' in gloss:
            return ('ɹˈəʊ','ɹˈoʊ')
        if t in ('lead','live','bow','refuse','tear') and '铅' not in gloss:
            return {'lead':'lˈiːd', 'live':'lˈɪv', 'bow':'bˈaʊ',
                    'refuse':'ɹɪfjˈuːz', 'tear':('tˈeə','tˈɛɹ')}[t]
    if t == 'read':
        if word in ('take something as read', 'take it as read'):
            return 'ɹˈɛd'
        if word.startswith('read some') or re.search(r'\[计\]|读取|读入|读出|只读|读写', gloss):
            return 'ɹˈiːd'
    if t == 'invalid' and re.search('无效|非法|不合|错误|不正确', gloss):
        return 'ɪnvˈælɪd'
    if t == 'minute' and re.search(r'\bper minute$|up to the minute|in a minute|每分|分钟', word+' '+gloss):
        return 'mˈɪnɪt'
    if t == 'wound' and re.search(r'创伤|伤口|损伤|创面|伤|创$', gloss) and not re.search('缠|绕',gloss):
        return 'wˈuːnd'
    if t == 'tear' and ('泪' in gloss or re.search('tear (duct|gas)',word)):
        return ('tˈɪə','tˈɪɹ')
    if t == 'tear' and re.search('撕|磨损|扯|拆毁', gloss):
        return ('tˈeə','tˈɛɹ')
    if t == 'row' and re.search(r'行|排|划船|\[计\]',gloss) and not re.search('争|吵',gloss):
        return ('ɹˈəʊ','ɹˈoʊ')
    if t == 'row' and re.search('吵|争论|争执',gloss):
        return 'ɹˈaʊ'
    if t == 'bass' and re.search('低音|低频|男低', gloss):
        return 'bˈeɪs'
    if t == 'bass' and '鱼' in gloss:
        return 'bˈæs'
    if t == 'live' and re.search(r'\blive (steam|weight|wire|show|music)\b', word):
        return 'lˈaɪv'
    if t == 'wind' and re.search(r'\bwind (up|down)\b',word):
        return 'wˈaɪnd'
    known = context(t, word, gloss)
    if known:
        phones={'led':'lˈɛd','liːd':'lˈiːd','waɪnd':'wˈaɪnd','wɪnd':'wˈɪnd','red':'ɹˈɛd',
                'riːd':'ɹˈiːd','laɪv':'lˈaɪv','lɪv':'lˈɪv','baʊ':'bˈaʊ','bəʊ':'bˈəʊ',
                'boʊ':'bˈoʊ','ˈmɪnɪt':'mˈɪnɪt'}
        if all(k in phones for k in known):
            return tuple(phones[k] for k in known)


def letters(w, i):
    digits = w.replace('.', '')
    speech = US_NAMES if i else NAMES
    ipa = US_ALPHABET if i else ALPHABET
    return (' '.join(speech[c] for c in digits), ' '.join(ipa[c] for c in digits))


def plan(entries):
    from dictionary_ipa import init_language, transcribe
    out, todo = {}, {}
    for w, gloss in entries.items():
        if w in INITIALS:
            out[w] = ['initials', ' '.join(w.replace('.', '').upper()), *(letters(w,i)[0] for i in (0,1))]
        elif w in SPECIAL:
            spoken, phones, ipa = SPECIAL[w]
            out[w] = ['special', spoken, phones, phones+('ɹ' if w=='a-lister' else '')]
        elif ' ' in w or '-' in w:
            full = expand(w)
            normalized = re.sub(r'(?<=\w)-(?=\w)', ' ', full)
            if not LETTERS.fullmatch(normalized):
                continue
            terms = normalized.split()
            choices = {}
            for n,t in enumerate(terms):
                if t in AMBIGUOUS:
                    value = reading(t, normalized, gloss)
                    if not value:
                        break
                    choices[n] = (value,value) if isinstance(value,str) else value
            else:
                if choices or full != w:
                    todo[w]=(normalized,choices)
                    out[w]=['phrase' if full!=w else 'sense',full]
    for i,accent in enumerate(ACCENTS):
        init_language(accent)
        texts = [t[0] for t in todo.values()]
        phrases = transcribe(texts)
        fallback = sorted({t for s,p in zip(texts,phrases) if len(p.split())!=len(s.split())
                           or any(x.count('ˈ')>1 for x in p.split()) for t in s.split()})
        singles=dict(zip(fallback,transcribe(fallback),strict=True))
        singles.update({'of':'əv','a':'ɐ','to':'tə','an':'ən','the':'ðə','and':'ənd'})
        for (w,(normalized,choices)),raw in zip(todo.items(),phrases,strict=True):
            tokens=raw.split()
            if len(tokens)!=len(normalized.split()) or any(t.count('ˈ')>1 for t in tokens):
                tokens=[singles[t] for t in normalized.split()]
            if any(not t or ' ' in t or t.count('ˈ')>1 for t in tokens):
                out.pop(w,None)
                continue
            for n,pair in choices.items():
                tokens[n]=pair[i]
            if w in out:
                out[w].append(' '.join(tokens))
    return out


# CMUdict is US English. Use the dictionary pronunciation only if the
# recording, its synthetic target and a single stress pattern all agree.
VOWELS = dict(zip("AA AE AH AO AW AY EH ER EY IH IY OW OY UH UW".split(),
                  "ɑː æ ʌ ɔː aʊ aɪ ɛ ɝː eɪ ɪ iː oʊ ɔɪ ʊ uː".split()))
CONSONANTS = dict(zip("CH DH HH JH NG SH TH ZH G Y".split(),"tʃ ð h dʒ ŋ ʃ θ ʒ ɡ j".split()))


def cmu_ipa(phones):
    tones = ''.join(p[-1] for p in phones if p[-1].isdigit())
    if tones.count('1') != 1:
        return
    raw = ''
    for p in phones:
        if p[-1].isdigit():
            raw += {'0':'', '1':'ˈ', '2':'ˌ'}[p[-1]]
            raw += {'AH0':'ə','ER0':'ər','IY0':'i'}.get(p,VOWELS[p[:-1]])
        else:
            raw += CONSONANTS.get(p,p.lower())
    return format_token(raw, False, '', {})


def cmu_readings(path, entries, records, ignore):
    from voice_ipa import check_stress
    require(sha(path.read_bytes())=='81917843c7f44ce2b094ac63873c2c7a4cf802040792c455ba3ca406891c3d22',path)
    words=defaultdict(set)
    for line in path.read_text().splitlines():
        term,*phones=line.partition('#')[0].split()
        term=term.split('(')[0]
        if term in entries:
            words[term].add(tuple(phones))
    out={}
    for w,variants in words.items():
        if len(variants)!=1 or w in ignore or not re.fullmatch('[a-z]{3,}',w):
            continue
        if w in AMBIGUOUS or re.search(r'缩略|缩写|简称|abbr\.|商标|品牌|超市|[=＝]',entries[w]):
            continue
        us=records[w][1]
        if not us:
            continue
        target, heard, pc, text, wc, dist, spelling, external, reference = us
        if not heard or not text or pc<.56 or wc<.45 or dist>.28 or external is None or external>.24 or reference>.20:
            continue
        if len(w)<=4 and (external>.01 or reference>.01):
            continue
        phones=next(iter(variants))
        pattern=''.join(p[-1] for p in phones if p[-1].isdigit())
        if target.count('ˈ')!=1 or not check_stress(target.replace('ɐ','ə').replace('ɚ','ə').replace('ᵻ','ɪ'),[pattern]):
            continue
        ipa=cmu_ipa(phones)
        if ipa:
            out[w]={'cmu':[None,ipa]}
    return out


def reviewed(folder, whisper):
    """Read back the exact audio slice for each term and reviewed accent."""
    from zipfile import ZipFile
    jobs=load(folder/'jobs.json')
    stamp=sha((folder/'jobs.json').read_bytes())
    with ZipFile(folder/'screened.zip') as z:
        reports=json.loads(z.read('reviews.json'))
        require(jobs.keys()==reports.keys(),folder)
        packs={}
        for key,(kind,spoken,gb,us) in jobs.items():
            w=key.split('#')[0]
            for i,(n,spot,signal,heard,decision) in enumerate(reports[key]):
                if n not in packs:
                    meta=json.loads(z.read(f'{n}.json'))
                    data=z.read(f'{n}.bin')
                    require(meta['jobs']==stamp and meta['sha']==sha(data),n)
                    packs[n]=(meta,data)
                meta,data=packs[n]
                require(spot==meta['ix'][key][i] and decision[:4]==[spoken.lower(),'patch',(gb,us)[i],False],key)
                off,size,ms=spot
                clip=data[off:off+size]
                require(len(clip)==size and clip.startswith(b'OggS') and clip[28:36]==b'OpusHead',key)
                if signal[-1] or decision[4]!='unflagged' or decision[5]:
                    continue
                phones,pc,text,wc=heard
                dist,spelling=decision[6:8]
                if not phones or not text:
                    continue
                exact=False
                if kind in ('initials','special'):
                    normalize=lambda s: re.sub('[^a-z]','',s.lower())
                    exact=normalize(whisper[key,i])==normalize(w)
                    confirmed=exact and (dist<=.5 or (spelling==0 and dist<=.65))
                    if pc<.5 or not confirmed and (dist>.34 or dist>.21 and spelling>.45):
                        continue
                elif pc<.55 or wc<.5 or dist>.35 or (dist>.22 and spelling>.2):
                    continue
                score=dist+.20*spelling-.10*pc-.05*wc-.25*exact
                yield w, i, kind, spoken, decision[2], score, clip, key


def select_clips(directory,jobs):
    selected={}
    checks=directory/'repairs-192b/whisper.jsonl'
    whisper={(key,i):text for key,i,text in map(json.loads,checks.read_text().splitlines())}
    require(len(whisper)==680, 'Incomplete independent recognition of short forms')
    for name,expected in (
        ('repairs-192','44d4ab45a645dc16e9489aad803bcc4792445038d1a87d83b8ad8c14de05ee9a'),
        ('repairs-192b','733836bcc8401311be98bc55a06174abac6441c2295fcfd44582059fb2696a43'),
    ):
        require(sha((directory/name/'screened.zip').read_bytes())==expected, name)
        for w,i,kind,spoken,raw,score,clip,key in reviewed(directory/name,whisper):
            canonical=jobs[w]
            if [kind,spoken]!=canonical[:2]:
                continue
            target=canonical[i+2]
            if kind in ('initials','special'):
                # Variants may change only the prosody. Never change the segmental reading.
                if re.sub('[ˈˌ ]','',raw)!=re.sub('[ˈˌ ]','',target):
                    continue
            elif raw!=target:
                continue
            if (w,i) not in selected or score<selected[w,i][0]:
                selected[w,i]=score,clip,key
    return selected


def transcriptions(w, row):
    kind,spoken,gb,us=row
    if kind=='initials':
        return [letters(w,i)[1] for i in (0,1)]
    if kind=='special':
        ipa=SPECIAL[w][2]
        return [ipa,ipa+('r' if w=='a-lister' else '')]
    words=spoken.replace('-',' ').split()
    result=[]
    for i,s in enumerate((gb,us)):
        parts=[format_token(t,i==0,token,{}) for token,t in zip(words,s.split(),strict=True)]
        result.append(' '.join(parts) if all(parts) else None)
    return result


def package(out, jobs, selected):
    payload=bytearray()
    slices={}
    index={}
    readings={}
    terms={}
    for w,row in sorted(jobs.items()):
        if row[0]!='phrase':
            terms[w]=row[1]
        result=transcriptions(w,row)
        clips=[]
        for i in (0,1):
            if (w,i) not in selected or not result[i]:
                result[i]=None
                clips.append(b'')
            else:
                clips.append(selected[w,i][1])
        if not any(clips):
            continue
        readings[w]={'checked':result}
        pair=tuple(clips)
        if pair not in slices:
            slices[pair]=len(payload)
            payload.extend(b''.join(pair))
        key=hashlib.sha256(w.encode()).digest()[:8]
        require(key not in index,w)
        index[key]=(slices[pair],*[len(clip) for clip in clips])
    require(0<len(payload)<250*1024*1024, 'Unexpected payload size')
    out.mkdir(parents=True,exist_ok=True)
    pack=sha(payload)[:16]
    table=b''.join(struct.pack('>8s8sIHH',key,bytes.fromhex(pack),*index[key]) for key in sorted(index))
    identifier=sha(table)[:16]
    (out/f'v1-{pack}.bin').write_bytes(payload)
    (out/f'ix-{identifier}.bin').write_bytes(table)
    (out/'voice-repairs.json').write_text(dump({'index':identifier,'terms':terms})+'\n')
    print('Audio files',pack,identifier,'bytes',len(payload),'terms',len(index),'unique',len(slices))
    return readings


def publish(readings):
    for c in string.ascii_lowercase:
        path=DICT/f'ipa-{c}.json'
        current=load(path)
        base={w:r for w,r in current.items() if not isinstance(r,dict) or not {'checked','cmu'} & r.keys()}
        additions={w:r for w,r in readings.items() if w.startswith(c)}
        require(not base.keys() & additions.keys(), c)
        base.update(additions)
        path.write_text(dump(dict(sorted(base.items())))+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path,help='Voice audit root, including the two repairs directories')
    parser.add_argument('--plan',type=Path,help='Only prepare the normalized synthesis jobs')
    parser.add_argument('--publish',action='store_true',help='Update tracked local dictionary and audio pointers')
    args=parser.parse_args()
    entries=previous_blanks()
    if args.plan:
        args.plan.write_text(dump(plan(entries)),encoding='utf-8')
        return
    from voice_ipa import collect
    root=args.root
    out=root/'repairs-192b'/'out'
    jobs=load(root/'repairs-192b/all.json')
    require(sha(dump(jobs).encode())=='22db36ff001d8bc925498b704b56fca3e6a65b6348ee948314754dac6ea820dc', 'Unrecognized plan')
    require(jobs.keys()<=entries.keys(), 'Unexpected headword in the queue')
    clips=select_clips(root,jobs)
    checked=package(out,jobs,clips)
    records=collect(root/'r2',root/'r2/publish',entries)
    us=cmu_readings(root/'audit/cmudict.dict',entries,records,jobs)
    require(not checked.keys() & us.keys(), 'Duplicate sources')
    refs={**checked,**us}
    print('Screened',Counter((jobs[w][0],bool(v['checked'][0]),bool(v['checked'][1])) for w,v in checked.items()))
    print('CMU',len(us),'total',len(refs),'phrases',sum(' ' in w for w in refs),'held',len(entries)-len(refs))
    (out/'references.json').write_text(dump(refs),encoding='utf-8')
    if args.publish:
        publish(refs)
        (ROOT/'src/voice-repairs.json').write_bytes((out/'voice-repairs.json').read_bytes())


if __name__=='__main__':
    main()
