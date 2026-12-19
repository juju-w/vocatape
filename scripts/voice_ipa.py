"""Supplement missing IPA with the phonemes of released VocaTape Opus clips.

Inputs are the offline audit archives and the published ix-*.bin index shards.
Only checked, non-superseded readings can enter the learner-facing dictionary.
"""
from pathlib import Path
from collections import Counter, defaultdict
import argparse
import gzip
import hashlib
import json
import re
import string
import struct
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DICT = ROOT / 'public/dictionary'
ACCENTS = ('gb', 'us')
VERSION = '307fbba396a16cdf401d9a36daffc54340c389e001382c81b5f4d64d6c4c3eb1'


def load(path):
    return json.loads(path.read_bytes())


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def missing():
    builtin = set(load(ROOT / 'src/lexicon.json'))
    blanks = {}
    for c in string.ascii_lowercase:
        refs = load(DICT / f'ipa-{c}.json')
        for w, (old, *senses) in load(DICT / f'{c}.json').items():
            if old or w in builtin:
                continue
            if w not in refs or isinstance(refs[w], dict) and 'audio' in refs[w]:
                blanks[w] = ' '.join(senses)
    return blanks


def released(directory):
    """Check each content-addressed binary table against the web client."""
    available = {}
    for slot, identifier in enumerate(load(ROOT / 'src/voice-shards.json')):
        raw = (directory / f'ix-{identifier}.bin').read_bytes()
        require(sha(raw)[:16] == identifier, identifier)
        for key, _, _, gb, us in struct.iter_unpack('>8s8sIHH', raw):
            require(key not in available and int.from_bytes(key[:2], 'big') >> 7 == slot, key)
            available[key] = (gb > 0, us > 0)
    return available


def reports(directory):
    done = set()
    for path in sorted(directory.glob('audit-*.zip')):
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if not name.endswith('.ok'):
                    continue
                key = name[:-3]
                meta = json.loads(z.read(name))
                raw = z.read(key + '.json.gz')
                require(key not in done and meta['key'] == key and meta['version'] == VERSION
                        and sha(raw) == meta['sha'], key)
                done.add(key)
                yield from json.loads(gzip.decompress(raw))
    expected = {f'x{i:05}' for i in range(2832)} | {'p0', 'p1', 'p2'}
    require(done == expected, 'Incomplete audio audit')


def collect(directory, index, blanks):
    # Multiple headwords can use one recording but have different review decisions.
    available = released(index)
    records = {w: [None, None] for w in blanks}
    seen = set()
    for accent, signal, asr, aliases in reports(directory):
        i = ACCENTS.index(accent)
        for w, risk, target, archived, tier, flags, distance, spelling, external, reference in aliases:
            if archived or w not in records:
                continue
            require((w, i) not in seen, w)
            seen.add((w, i))
            key = hashlib.sha256(w.encode()).digest()[:8]
            live = available.get(key, (False, False))[i]
            require(live == (tier == 'unflagged' and not flags), (w, accent))
            if live:
                require(not signal[-1] and target, (w, accent))
                records[w][i] = [target, *asr, distance, spelling, external, reference]
    require(len(seen) == len(records) * 2, 'Missing term or accent')
    return records


# Raw eSpeak stress precedes the vowel, while the display form marks the
# syllable. Keep GB and US independent, including non-rhotic vowels.
VOWELS = 'aeiouɑæɒɔəɛɜɝɪʊʌ'
ALLOWED = re.compile(r'[abdefhijklmnoprstuvwxzɑæɒɔəɛɜɝɡɾðŋʃʒθɪʊʌˈˌː]+')
ONSET = re.compile(r'(str|spr|skr|spl|skw|skj|[ptkbdɡfθʃ]r|[pkbɡfs]l|[skt]w|[ptkbdɡfmvnhls]j|tʃ|dʒ|s[ptkmn]|[bdfhjklmnprstvwzðɡɾʃʒθ])$')
LETTERS = re.compile(r"^[a-z]+(?:[ '-][a-z]+)*$")
CAUTION = re.compile(r'人名|地名|姓氏|音译|译名|商标|品牌|公司|城市名|超市|游戏名')
FOREIGN = re.compile(r'\[(拉|拉丁|拉丁语|法语|德语|日语)\]|拉丁文|拉丁语|法语音译')
INITIALS = re.compile(r'缩略|缩写|简称|[=＝][A-Z]|\[=|abbr\.')
AMBIGUOUS = set('lead wind bow read live tear bass minute wound sow row dove does polish refuse invalid sewer slough'.split())
LETTER_A = re.compile(r'^a-|\b(?:grade|class|form|type|group|point|level|vitamin|hepatitis) a\b| a$')
NUCLEUS = re.compile(r'aɪ|aʊ|eɪ|oʊ|əʊ|ɔɪ|['+VOWELS+']')
ALPHABET = dict(zip(string.ascii_lowercase,
                    'eɪ biː siː diː iː ɛf dʒiː eɪtʃ aɪ dʒeɪ keɪ ɛl ɛm ɛn əʊ piː kjuː ɑː ɛs tiː juː viː dʌbəljuː ɛks waɪ zɛd'.split()))
US_ALPHABET = {**ALPHABET, 'o': 'oʊ', 'r': 'ɑːr', 'z': 'ziː'}


def lexical_checks(root):
    """Use the original capitalization and CMUdict's stressed vowel positions."""
    case = root / 'case.json'
    cmu = root / 'audit/cmudict.dict'
    require(sha(case.read_bytes()) == '3ef59df59bd1d61211674b260cb243f23fe6b354e1509e687ed277d627a5b9de', case)
    require(sha(cmu.read_bytes()) == '81917843c7f44ce2b094ac63873c2c7a4cf802040792c455ba3ca406891c3d22', cmu)
    stress = defaultdict(set)
    for line in cmu.read_text().splitlines():
        key, *phones = line.partition('#')[0].split()
        pattern = ''.join(p[-1] for p in phones if p[-1].isdigit())
        if '1' in pattern:
            stress[key.split('(')[0]].add(pattern)
    return set(load(case)), stress


def check_stress(ipa, patterns):
    if not patterns or 'ˈ' not in ipa:
        return True
    count = len(NUCLEUS.findall(ipa))
    peak = len(NUCLEUS.findall(ipa.split('ˈ')[0]))
    # Different syllable counts can reflect legitimate vowel reduction.
    aligned = [p for p in patterns if len(p) == count]
    return not aligned or any(p[peak] == '1' for p in aligned)


def initials(word, raw, british):
    if not re.fullmatch('[a-z]{2,7}', word):
        return
    names = ALPHABET if british else US_ALPHABET
    expected = ' '.join(names[c] for c in word)
    observed = re.sub(r'[ˌˈ ]', '', raw).replace('ɹ', 'r')
    if observed == expected.replace(' ', ''):
        return expected.replace('dʌbəljuː', 'ˈdʌbəljuː')


def compound_parts(records):
    """Index similar recordings for finding boundaries, never substitute their phones."""
    want = {t for w in records if '-' in w for t in re.split('[- ]', w)}
    forms = [defaultdict(set), defaultdict(set)]
    for word, rows in records.items():
        if '-' in word:
            continue
        tokens = word.split()
        for i, row in enumerate(rows):
            if not row or row[5] > .25:
                continue
            raw = row[0].split()
            if len(tokens) == len(raw):
                for w, t in zip(tokens, raw):
                    if w in want and t.count('ˈ') == 1:
                        forms[i][w].add(t)
    return forms


def boundary(raw, left, right, forms):
    cuts = {len(s) for s in forms.get(left, ()) if raw.startswith(s)}
    cuts.update(len(raw)-len(s) for s in forms.get(right, ()) if raw.endswith(s))
    return next(iter(cuts)) if len(cuts) == 1 else None


def format_token(raw, british, spelling, forms, patterns=None):
    # Broad phonemic notation for glottalized /t/ before syllabic /n/.
    p = raw.replace('ʔn̩', 'tən').replace('ɹ', 'r').replace('ɐ', 'ə').replace('ᵻ', 'ɪ')
    p = p.replace('ɚ', 'ər').replace('rr', 'r')
    if not british:
        p = p.replace('ɜːr', 'ɝː').replace('ɜː', 'ɝː')
    p = re.sub(r'a(?![ɪʊ])', 'æ', p)
    if not ALLOWED.fullmatch(p) or not any(ch in VOWELS for ch in p):
        return
    # A compound may have multiple strong beats. Do not silently move a
    # primary stress to another syllable of a single lexical word.
    if spelling.count('-') == 1 and p.count('ˈ') == 2:
        if not british and patterns:
            # Retain the primary beat that agrees with the whole CMU headword.
            counts = len(NUCLEUS.findall(p))
            peaks = {s.index('1') for s in patterns if len(s) == counts and s.count('1') == 1}
            if peaks == {len(NUCLEUS.findall(p.split('ˈ')[0]))}:
                p = 'ˌ'.join(p.rsplit('ˈ', 1))
        if re.search('-[aeiou]', spelling) and p.count('ˈ') == 2:
            # A stressed vowel can be well inside the second component.
            # Split only where the concatenation matches a known reading.
            a, b = spelling.split('-')
            cut = boundary(raw, a, b, forms)
            if cut and raw[:cut].count('ˈ') == 1 and raw[cut:].count('ˈ') == 1:
                left = format_token(raw[:cut], british, a, forms)
                right = format_token(raw[cut:], british, b, forms)
                if left and right:
                    return left + ' ' + right
    p = re.sub(r'ˈ(?=.*ˈ)', 'ˌ', p)
    chunks = re.split('([ˈˌ])', p)
    for i in range(1, len(chunks), 2):
        before, after = chunks[i-1], chunks[i+1]
        if not after or after[0] not in VOWELS:
            return
        if i == 1 and not any(ch in VOWELS for ch in before):
            onset = before
        else:
            m = ONSET.search(before)
            onset = m[0] if m else ''
        if onset:
            chunks[i-1] = before[:-len(onset)]
            chunks[i+1] = onset + after
    ipa = ''.join(chunks)
    if re.search(r'[ˈˌ]{2}|[ˈˌ]$|ːː|ː[ˈˌ]ː', ipa):
        return
    if ipa.count('ˈ') == 1 and 'ˌ' not in ipa and len(NUCLEUS.findall(ipa)) == 1:
        ipa = ipa.replace('ˈ', '')
    if spelling == 'wideband' and ipa == 'ˈwaɪdbænd':
        return 'ˈwaɪdˌbænd'
    return ipa


def term_risk(word, gloss, rows):
    if not any(rows):
        return 'not released'
    if not LETTERS.fullmatch(word) or LETTER_A.search(word):
        return 'spelling'
    if re.search(r'\b(sb|sth|smb|smth|sbd|sby)\b', word):
        # These represent slots in a phrase. Reading them letter by letter
        # is not evidence for the pronunciation of somebody or something.
        return 'placeholder'
    if FOREIGN.search(gloss) or ('[法]' in gloss and re.search(r'\b(et|uxorem|juris|sine|facie|quod|de jure)\b', word)):
        return 'foreign expression'
    if AMBIGUOUS.intersection(re.split('[- ]', word)) or word == 'authorization to use':
        return 'ambiguous sense'
    if word in ('vitasoy', 'govt'):
        return 'uncertain reading'


def candidate(word, gloss, row, british, acronym, patterns, forms):
    if row is None:
        return None, 'held audio'
    raw, heard, confidence, text, text_confidence, dist, spelling, external, reference = row
    if not heard or not text or confidence < .50 or text_confidence < .40:
        return None, 'weak recognition'
    if dist > .40 and (spelling > .16 or dist > .55):
        return None, 'weak phonetic match'
    if reference is not None and reference > .40:
        return None, 'reference conflict'
    if acronym:
        letters = initials(word, raw, british)
        if letters and dist <= .24 and (spelling <= .25 or confidence >= .78):
            return letters, 'accepted'
        return None, 'abbreviation'
    if CAUTION.search(gloss):
        corroborated = reference is not None and reference <= .25 and external <= .32
        if not corroborated and not (spelling <= .20 and text_confidence >= .80 and dist <= .20):
            return None, 'uncertain name'
        if dist > .28 or confidence < .78:
            return None, 'uncertain name'
    if len(word) <= 4 and spelling > .4 and (dist > .2 or confidence < .80):
        return None, 'short word'
    if 'ˈ' not in raw or abs(len(raw.split()) - len(word.split())) > word.count('-'):
        return None, 'token count'
    # Noun. Check the lexical stress separately from two audible beats.
    if word == 'check-in' and raw == 'tʃˈɛkˈɪn':
        return 'ˈtʃek.ɪn', 'accepted'
    tokens = raw.split()
    words = word.split()
    if len(words) != len(tokens):
        words = word.replace('-', ' ').split()
        if len(words) != len(tokens):
            return None, 'token count'
    parts = []
    for w, t in zip(words, tokens):
        if len(w) == 1 and w not in ('a', 'i'):
            pronounced = re.sub(r'[ˈˌ]', '', t.replace('ɹ', 'r'))
            if pronounced != (ALPHABET if british else US_ALPHABET)[w]:
                return None, 'isolated letter'
        if t.count('ˈ') > w.count('-') + 1:
            return None, 'multiple stresses'
        part = format_token(t, british, w, forms, patterns)
        if not part:
            return None, 'unsupported notation'
        parts.append(part)
    ipa = ' '.join(parts)
    if not british and not check_stress(ipa, patterns):
        return None, 'stress conflict'
    return ipa, 'accepted'


def generate(records, blanks, uppercase, stress):
    out, reasons, held = {}, Counter(), {}
    forms = compound_parts(records)
    for w, rows in records.items():
        reason = term_risk(w, blanks[w], rows)
        if reason:
            reasons[reason] += 1
            held[w] = reason
            continue
        acronym = (w in uppercase or INITIALS.search(blanks[w]) or len(w) < 3
                   or not re.search('[aeiouy]', w))
        result = [candidate(w, blanks[w], r, i == 0, acronym, stress.get(w), forms[i])
                  for i, r in enumerate(rows)]
        pair = [v for v, _ in result]
        if any(pair):
            out[w] = {'audio': pair}
            reasons['both' if all(pair) else 'gb only' if pair[0] else 'us only'] += 1
        else:
            reason = next((r for _, r in result if r != 'held audio'), 'held audio')
            reasons[reason] += 1
            held[w] = reason
    return out, reasons, held


def publish(out, dest):
    additions = defaultdict(dict)
    for word, entry in out.items():
        additions[word[0]][word] = entry
    dest.mkdir(exist_ok=True, parents=True)
    for c in string.ascii_lowercase:
        name = f'ipa-{c}.json'
        current = load(DICT / name)
        refs = {w: row for w, row in current.items()
                if not isinstance(row, dict) or 'audio' not in row}
        require(not refs.keys() & additions[c].keys(), 'Overlapping references')
        refs.update(additions[c])
        (dest / name).write_text(dump(dict(sorted(refs.items()))) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Voice audit directory with r2/, audit/ and case.json')
    parser.add_argument('--dest', type=Path, default=DICT)
    parser.add_argument('--audit', type=Path, help='Optional local JSON report of held entries')
    args = parser.parse_args()
    blanks = missing()
    checks = lexical_checks(args.root)
    audio = args.root / 'r2'
    records = collect(audio, audio / 'publish', blanks)
    out, counts, held = generate(records, blanks, *checks)
    require(len(out) + len(held) == len(blanks) and len(out), 'Empty or incomplete result')
    print('Added:', len(out), 'including phrases:', sum(' ' in w for w in out))
    print('Held:', len(held), counts)
    if args.audit:
        args.audit.write_text(dump(held), encoding='utf-8')
    publish(out, args.dest)


if __name__ == '__main__':
    main()
