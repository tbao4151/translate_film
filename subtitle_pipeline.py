"""Source reconciliation, bounded sentence grouping, and translation QC.
No models or platform-specific libraries are imported here.
"""
from __future__ import annotations
from dataclasses import replace
import re
import unicodedata
from bisect import bisect_left
from difflib import SequenceMatcher

SOURCE_VERSION = 1
GROUP_VERSION = 2
QC_VERSION = 1
HAN = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]')


def compact(text):
    return ''.join(c for c in unicodedata.normalize('NFKC', text) if not c.isspace() and not unicodedata.category(c).startswith('P'))


def merge_sources(ocr, asr, duration):
    """Prefer visual text; add only genuinely uncovered ASR cues, not duplicates.
    Partially covered ASR is reported rather than inventing timings for words.
    """
    visual = sorted(ocr, key=lambda c: (c.start, c.end))
    speech = sorted(asr, key=lambda c: (c.start, c.end))
    starts = [c.start for c in visual]
    result = list(visual)
    audit = {'ocr': len(visual), 'asr': len(speech), 'asr_added': 0, 'asr_covered': 0, 'partial_review': [], 'conflicts': []}
    left = 0
    for c in speech:
        while left < len(visual) and visual[left].end <= c.start:
            left += 1
        near = visual[max(0, left-1):bisect_left(starts, c.end + .35)]
        overlaps = [x for x in near if x.start < c.end and x.end > c.start]
        if overlaps:
            covered = sum(max(0, min(c.end, x.end)-max(c.start, x.start)) for x in overlaps)
            ratio = min(1., covered/max(.001, c.end-c.start))
            text = ''.join(x.text for x in overlaps)
            similarity = SequenceMatcher(None, compact(c.text), compact(text), autojunk=False).ratio()
            audit['asr_covered'] += 1
            if ratio < .65 and similarity < .8:
                audit['partial_review'].append({'start': c.start, 'end': c.end, 'asr': c.text, 'ocr': text, 'coverage': round(ratio,3)})
            elif similarity < .35:
                audit['conflicts'].append({'start': c.start, 'end': c.end, 'asr': c.text, 'ocr': text})
            continue
        # Small timestamp jitter can put matching speech just outside a visual cue.
        if any(min(abs(c.start-x.end), abs(x.start-c.end)) <= .35 and
               compact(c.text) and SequenceMatcher(None, compact(c.text), compact(x.text), autojunk=False).ratio() >= .85 for x in near):
            audit['asr_covered'] += 1
            continue
        a,b=max(0,c.start),min(duration,c.end)
        if b-a >= .08:
            result.append(replace(c,start=a,end=b)); audit['asr_added'] += 1
    result.sort(key=lambda c:(c.start,c.end))
    return result, audit


# Conservative grammar hints, not a speaker diarizer. Complete punctuation,
# speaker boundaries marked in the source, and pauses always win.
END = re.compile(r'[。！？!?；;…]$')
SPEAKER = re.compile(r'^(?:[-—]|[^：:\s]{1,12}[：:])')
LEAD = ('因为','所以','因此','但是','但','并且','而且','如果','虽然','不过','还是','不然','以及','完全','不足以','只能','就是','才会','也就','然后','接着','而','却','从','对于','为了','由于','既然','只要','除非','以至于','可见')
STANDALONE = frozenset(('请进','请坐','再见','你好','谢谢','对不起','没关系','好的','知道了','明白了','不行','等等','走吧','进来','出去','闭嘴','不要','晚安','早安','我知道了','我明白了','好痛','太好了','怎么了','您怎么了','你怎么了'))
TURN_START = re.compile(r'^(?:是的|不是的|对的|抱歉|对不起|少爷$|小姐$|老爷$|夫人$|[^，。！？]{1,4}(?:院长|医生|总裁|先生|小姐|少爷|夫人|总)$)')
NEW_CLAUSE = ('并且','因此','所以','但是','不过','而且','然后','接着','另外','此外')
INCOMPLETE = ('意思是','原因是','情况是','结果是','我认为','我觉得','我猜','我想','我','你','您','他','她','我们','他们','她们','的','把','被','给','让','因为','虽然','如果','而且','并且','但','因此','所以','位置','受伤处','的伤','推测','发誓','转移后','整件事','看','到','说','是','在','有','没有')


def can_join(first, prev, nxt, text, max_gap=.42, max_span=6.5, max_chars=46):
    return (0 <= nxt.start-prev.end+1e-6 <= max_gap+1e-6 and
            nxt.end-first.start <= max_span and len(compact(text+nxt.text)) <= max_chars and
            not END.search(prev.text.strip()) and compact(prev.text) not in STANDALONE and
            not SPEAKER.match(nxt.text.strip()) and not TURN_START.match(compact(nxt.text)))


def join_cues(cues, groups):
    out=[]
    for ids in groups:
        first,last=cues[ids[0]],cues[ids[-1]]
        # A Chinese comma separates original visual fragments and keeps the
        # original wording intact; no inferred or invented source content.
        pieces=[]
        for i in ids:
            t=cues[i].text.strip()
            if pieces and not re.search(r'[，。！？、；：,.!?;:]$',pieces[-1]): pieces.append('，')
            pieces.append(t)
        out.append(replace(first,end=last.end,text=''.join(pieces)))
    return out


def smart_groups(cues):
    """Merge strong grammatical continuations and short fragments within bounds."""
    groups=[]
    for i,c in enumerate(cues):
        if not groups:
            groups.append([i]); continue
        ids=groups[-1]; prev=cues[ids[-1]]; t=''.join(cues[j].text for j in ids)
        a,b=compact(prev.text),compact(c.text)
        strong=(b.startswith(LEAD) or a.endswith(INCOMPLETE) or
                (len(a)<=4 and prev.end-prev.start<=1.05 and not a.endswith(('吗','吧','呢','呀','啊'))))
        new_clause = len(ids)>=2 and b.startswith(NEW_CLAUSE) and prev.end-cues[ids[0]].start>=1.8
        if strong and not new_clause and can_join(cues[ids[0]],prev,c,t): ids.append(i)
        else: groups.append([i])
    return groups


def validate_groups(cues, groups):
    if not isinstance(groups,list) or not groups: raise ValueError('Empty grouping')
    flat=[]
    for ids in groups:
        if not isinstance(ids,list) or not ids or any(type(i) is not int or i<0 or i>=len(cues) for i in ids):
            raise ValueError('Invalid grouping ID')
        if ids != list(range(ids[0],ids[-1]+1)): raise ValueError('Non-contiguous grouping')
        for k,i in enumerate(ids[1:],1):
            if not can_join(cues[ids[0]],cues[ids[k-1]],cues[i],''.join(cues[j].text for j in ids[:k])):
                raise ValueError('Grouping crosses timing or sentence limits')
        flat.extend(ids)
    if flat != list(range(len(cues))): raise ValueError('Grouping loses or repeats subtitles')
    return groups


from ollama_recovery import is_deferred


def translation_issues(zh, vi, glossary=None, duration=None):
    """Deterministic flags; these are not a guarantee of semantic correctness."""
    vi = vi.strip() if isinstance(vi,str) else ''
    flags=[]
    if not vi: return ['Bản dịch rỗng']
    if is_deferred(vi): flags.append('Chưa dịch')
    if HAN.search(vi): flags.append('Còn chữ Trung')
    if not any(c.isalpha() and not HAN.match(c) for c in vi): flags.append('Không có lời thoại tiếng Việt')
    norm=unicodedata.normalize('NFC',vi).casefold()
    remaining=zh
    for name, target in sorted((glossary or {}).get('names',{}).items(),key=lambda x:-len(x[0])):
        if name in remaining:
            remaining=remaining.replace(name,'')
            if unicodedata.normalize('NFC',target).casefold() not in norm:
                flags.append('Thiếu thuật ngữ: '+name+' → '+target)
    # Exact written digits only, avoiding guesses about Chinese numerals.
    source_numbers=re.findall(r'\d+',zh); target_numbers=re.findall(r'\d+',vi)
    if source_numbers and target_numbers and not all(n in target_numbers for n in source_numbers):
        flags.append('Cần kiểm tra số liệu')
    if len(vi)>100 or (duration and len(vi)/max(.2,duration)>32): flags.append('Phụ đề quá dài')
    return flags


def hard_issues(flags):
    return any(x in ('Chưa dịch','Còn chữ Trung','Bản dịch rỗng','Không có lời thoại tiếng Việt') for x in flags)
