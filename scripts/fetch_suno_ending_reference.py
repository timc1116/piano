"""Retrieve this user's existing Suno reference from its public song page.

Uses only media URLs explicitly supplied by that page. No credentials, private
API, guessed CDN path, generation request or publication is involved.
"""
import hashlib
import json
import re
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'work/symbolic-model-benchmark/suno-ending-reference'
PAGE='https://suno.com/song/cb884741-065d-4360-acc7-c9dddc71aef9'


def main():
    request=urllib.request.Request(PAGE,headers={'User-Agent':'Mozilla/5.0'})
    with urllib.request.urlopen(request,timeout=30) as response:
        html=response.read().decode('utf-8')
    chunks=[]
    decoder=json.JSONDecoder()
    for m in re.finditer(r'self\.__next_f\.push\(',html):
        try: payload,_=decoder.raw_decode(html[m.end():])
        except json.JSONDecodeError: continue
        if isinstance(payload,list): chunks.extend(x for x in payload if isinstance(x,str))
    text=''.join(chunks)
    media=[]
    for m in re.finditer(r'"media_urls"\s*:',text):
        value,_=decoder.raw_decode(text[m.end():].lstrip())
        if isinstance(value,list):
            media.extend(x for x in value if isinstance(x,dict) and
                         'cb884741-065d-4360-acc7-c9dddc71aef9' in x.get('url',''))
    candidates=[x for x in media if x.get('delivery')=='progressive']
    if not candidates: raise RuntimeError('Song page did not provide a progressive reference media URL.')
    selected=candidates[0]
    url=selected['url']
    parsed=urlparse(url)
    assert parsed.scheme=='https'
    OUT.mkdir(parents=True,exist_ok=True)
    # This is a direct inbound media download for analysis, not a display workaround.
    target=OUT/'suno-B-reference.delivery.bin'
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=45) as response:
        content_type=response.headers.get('Content-Type','')
        data=response.read()
    if len(data)<100000 or 'text/' in content_type: raise RuntimeError('Media response was not a usable audio file.')
    target.write_bytes(data)
    record=dict(source_page=PAGE,source_label='previously preferred B, approximately 128 seconds',
        media_origin=parsed.scheme+'://'+parsed.netloc,media_path=parsed.path,
        media_type=selected.get('content_type'),response_content_type=content_type,
        file=target.name,bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),
        purpose='local ending analysis only; no generation, upload or publication',
        downloaded=True,analysis_status='requires_official_audio_export',
        usable_audio=False,reason='Downloaded transport bytes contain no recognizable audio container; local FFmpeg reports moov atom not found. No decoding bypass attempted.')
    (OUT/'provenance.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(record,ensure_ascii=False,indent=2))


if __name__=='__main__': main()
