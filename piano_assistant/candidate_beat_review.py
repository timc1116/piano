"""Reviewed full-song clock on the exact candidate's own audio timeline."""
from hashlib import sha256
from math import floor,gcd,isfinite
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import soundfile as sf

from . import candidate_score,duet_review,meter_choices as meters

SCHEMA="candidate-beat-review-v1"
MIN_BPM=35
MAX_BPM=250


def sound(row):
    path=Path(row["path"])
    duet_review.check_file(path,row["id"],"Candidate mix")
    return path


def detect(row):
    from scipy.signal import resample_poly
    from .beat_candidates import estimate_beats,SAMPLE_RATE
    path=sound(row)
    with sf.SoundFile(path) as audio:
        if not 0<audio.frames/audio.samplerate<=480 or not 1<=audio.channels<=2:
            raise ValueError("unsupported audio")
        source_rate=audio.samplerate
        mono=audio.read(dtype="float32",always_2d=True).mean(axis=1)
    divisor=gcd(source_rate,SAMPLE_RATE)
    if source_rate!=SAMPLE_RATE:
        mono=resample_poly(mono,SAMPLE_RATE//divisor,source_rate//divisor)
    result=estimate_beats(mono,SAMPLE_RATE)
    tracked=next((c for c in result["candidates"] if c["id"]=="tracked"),None)
    if result["status"]!="candidate" or not tracked:
        return dict(bpm=None,pulse=None,status="weak")
    bpm=tracked["grid_draft"]["tempo_map"][0]["bpm"]
    pulse=tracked["grid_draft"]["origin_seconds"]
    if not MIN_BPM<=bpm<=MAX_BPM or not 0<=pulse<row["duration"]:
        return dict(bpm=None,pulse=None,status="weak")
    return dict(bpm=round(bpm,3),pulse=round(pulse,3),status="candidate")


def _number(value):
    if type(value) not in (int,float) or not isfinite(value):
        raise ValueError("invalid timing")
    return float(value)


def beat_unit_scale(meter, unit, denominator=None, grouping=None):
    """Number of quarter notes per tap; legacy simple meters stay quarter-based."""
    if meter==0:
        if unit=='quarter':
            return 1.
        raise ValueError('Invalid preview tap unit')
    den=denominator if denominator is not None else meters.denominator_for(meter,{})
    return meters.tap_scale(den,meters.definition(meter,den,grouping),unit)


def click_pattern(meter, unit, denominator=None, grouping=None):
    """Return quarter-note spacing and accent levels (downbeat=2, pulse=1)."""
    if not meter:
        return 1., (1,)
    den=denominator if denominator is not None else meters.denominator_for(meter,{})
    groups=meters.definition(meter,den,grouping)
    pulse=meters.tap_scale(den,groups,unit)
    if den!=8 or unit!='eighth':
        return pulse,(2,) + (1,)*(len(groups)-1)
    levels=tuple(level for i,g in enumerate(groups) for level in [2 if not i else 1]+[0]*(g-1))
    return .5,levels


def parameters(row,settings,*,preview=False):
    input_bpm=_number(settings.get("bpm"))
    downbeat=_number(settings.get("first"))
    meter=settings.get("meter")
    pickup=settings.get("pickup",0)
    denominator=meters.denominator_for(meter,settings)
    if type(meter) is not int or (meter==0 and (not preview or denominator!=4)):
        raise ValueError('Invalid meter')
    groups=meters.definition(meter,denominator,settings.get('grouping')) if meter else (1,)
    unit=settings.get("tap_unit",meters.default_tap(denominator,groups))
    bpm=input_bpm*beat_unit_scale(meter,unit,denominator,groups)
    if (not MIN_BPM<=bpm<=MAX_BPM or not 0<=downbeat<row["duration"]
            or type(pickup) is not int or not 0<=pickup<max(1,meter)):
        raise ValueError("invalid settings")
    quarter=60/bpm
    pickup_quarters=pickup*float(meters.unit_quarters(denominator))
    left=downbeat-pickup_quarters*quarter
    if left<-.02:
        raise ValueError("pickup before recording")
    return bpm,downbeat,meter,pickup,max(0.,left)


def timing(row,settings):
    bpm,first,meter,pickup,start=parameters(row,settings)
    denominator=meters.denominator_for(meter,settings)
    groups=meters.definition(meter,denominator,settings.get('grouping'))
    unit=settings.get('tap_unit',meters.default_tap(denominator,groups))
    period=60/bpm
    end=float(row["duration"])
    span=end-start
    pickup_quarters=pickup*float(meters.unit_quarters(denominator))
    if span<period*(pickup_quarters+1):
        raise ValueError("not enough music after first beat")
    pos=span/period
    whole=int(floor(pos+1e-9))
    fraction=pos-whole
    if fraction<1/64:
        beats=[start+k*period for k in range(whole)] + [end]
        tail=1.
    else:
        beats=[start+k*period for k in range(whole+1)] + [end]
        tail=float(fraction)
    return dict(candidate=row["id"],song=candidate_score.candidate_identity(row),
                meter=meter,beats=beats,fifths=0,
                clock=dict(schema=SCHEMA,status="user_confirmed",bpm=settings["bpm"],first=first,
                           pickup=pickup,tail=tail,denominator=denominator,grouping=list(groups),tap_unit=unit))


def validate_profile(row,doc):
    clock=doc.get("clock")
    if not (isinstance(clock,dict) and clock.get("schema")==SCHEMA and clock.get("status")=="user_confirmed"):
        raise ValueError("invalid reviewed candidate timing")
    expected=timing(row,dict(clock,meter=doc.get("meter")))
    original=doc.get("beats")
    if (type(original) is not list or len(original)!=len(expected["beats"])
            or any(abs(_number(a)-b)>1e-6 for a,b in zip(original,expected["beats"]))
            or abs(_number(clock["tail"])-expected["clock"]["tail"])>1e-6):
        raise ValueError("candidate timing changed")
    return expected


def leading_guard(path,start):
    if start<.021:
        return
    with sf.SoundFile(path) as audio:
        # A few milliseconds of clock/sample rounding shouldn't force a fake pickup.
        for block in audio.blocks(frames=max(0,int((start-.02)*audio.samplerate)),
                                  blocksize=32768,dtype="float32",always_2d=True):
            if len(block) and float(np.max(np.abs(block)))>10**(-47/20):
                raise ValueError("audible notes before reviewed start")


def render_review(row,settings,target):
    bpm,downbeat,meter,pickup,left=parameters(row,settings,preview=True)
    path=sound(row)
    start=max(0.,max(left,downbeat-2.))
    length=min(12.,row["duration"]-start)
    if length<.2:
        raise ValueError("preview too short")
    with sf.SoundFile(path) as source:
        rate=source.samplerate
        offset=round(start*rate)
        source.seek(offset)
        dry=source.read(round(length*rate),dtype="float32",always_2d=True)
    wet=dry.copy()
    origin=offset/rate
    denominator=meters.denominator_for(meter,settings)
    groups=meters.definition(meter,denominator,settings.get('grouping')) if meter else (1,)
    click_step, accents = click_pattern(meter,settings.get("tap_unit",meters.default_tap(denominator,groups)),denominator,groups)
    period=60/bpm*click_step
    first=int(floor((origin-downbeat)/period))
    for k in range(first,first+2+int(np.ceil(12/period))):
        at=round(((downbeat+k*period)-origin)*rate)
        if not 0<=at<len(wet):
            continue
        level=accents[k%len(accents)]
        if k<0 or settings.get("accent",True) is not True:
            level=min(level,1)
        size=min(round(rate*.045),len(wet)-at)
        t=np.arange(size)/rate
        wave=([.055,.10,.16][level]*np.sin(2*np.pi*[770,930,1320][level]*t)*np.exp(-65*t))
        wet[at:at+size]+=wave[:,None]
    gain=min(1.,.98/max(.98,float(np.max(np.abs(wet))),float(np.max(np.abs(dry)))))
    sf.write(target[0],dry*gain,rate,subtype="PCM_16")
    sf.write(target[1],wet*gain,rate,subtype="PCM_16")
    return len(dry)/rate,origin


def save_review(project,row,old,settings,target):
    if not old or old.get("schema")!=candidate_score.SCHEMA or old.get("candidate")!=row["id"]:
        raise ValueError("no stems for this candidate")
    if settings.get("confirmed") is not True:
        raise ValueError("confirmation required")
    new=timing(row,settings)
    previous=old.get("clock") or {}
    if (not old.get("timing_pending") and previous and old.get("meter")==new["meter"]
            and meters.denominator_for(old['meter'],previous)==new['clock']['denominator']
            and meters.definition(old['meter'],new['clock']['denominator'],previous.get('grouping'))==tuple(new['clock']['grouping'])
            and len(old.get("beats",[]))==len(new["beats"])
            and all(abs(_number(a)-b)<1e-7 for a,b in zip(old["beats"],new["beats"]))
            and abs(_number(previous["first"])-new["clock"]["first"])<1e-7):
        raise ValueError("candidate timing is unchanged")
    leading_guard(sound(row),new["beats"][0])
    for stem in old["tracks"].values():
        if stem.get("path") and stem.get("kind")=="isolated" and not stem.get("review"):
            # The mix guard alone can miss an early stem attack at low gain.
            leading_guard(Path(stem["path"]),new["beats"][0])
    target=Path(target).resolve()
    if target==Path(project).resolve() or target.suffix.lower()!=".piano" or target.exists():
        raise ValueError("new project name required")
    new['fifths']=old.get('fifths',0)
    profile=dict(old,**new,timing_pending=False)
    profile["tracks"]=list(old["tracks"].values())
    with TemporaryDirectory(dir=target.parent) as temp:
        plan=Path(temp)/"review.json"
        plan.write_text(json.dumps(profile,ensure_ascii=False),"utf8")
        return duet_review.bind(project,row,plan,target=target)


def same_bar_settings(old,meter):
    """3/4 and 6/8 share a bar length; preserve the saved quarter clock."""
    current=old.get('meter')
    clock=old.get('clock') or {}
    if ({current,meter}!={3,6} or clock.get('schema')!=SCHEMA
            or clock.get('status')!='user_confirmed' or old.get('timing_pending')):
        raise ValueError('This score needs its beat settings reviewed separately')
    if meters.denominator_for(current,clock)!={3:4,6:8}[current]:
        raise ValueError('This score does not use a compatible meter')
    old_unit=clock.get('tap_unit','dotted-quarter' if current==6 else 'quarter')
    new_unit='dotted-quarter' if meter==6 else 'quarter'
    pickup=clock['pickup']
    if current==6 and pickup%2:
        raise ValueError('This pickup needs a separate beat review')
    return dict(confirmed=True,meter=meter,denominator={3:4,6:8}[meter],first=clock['first'],tap_unit=new_unit,
                bpm=clock['bpm']*beat_unit_scale(current,old_unit)/beat_unit_scale(meter,new_unit),
                pickup=(pickup*2 if meter==6 else pickup//2))


def save_same_bar_meter(project,row,old,meter,target):
    settings=same_bar_settings(old,meter)
    new=timing(row,settings)
    if (len(old['beats'])!=len(new['beats']) or any(abs(a-b)>1e-7 for a,b in zip(old['beats'],new['beats'])) or
            abs(old['clock']['tail']-new['clock']['tail'])>1e-7):
        raise ValueError('The saved timing does not match the proposed meter')
    target=Path(target).resolve()
    if target==Path(project).resolve() or target.suffix.lower()!=".piano" or target.exists():
        raise ValueError('Choose a new project filename')
    profile=dict(old,meter=meter,clock=new['clock'],tracks=list(old['tracks'].values()))
    with TemporaryDirectory(dir=target.parent) as temp:
        plan=Path(temp)/'review.json'
        plan.write_text(json.dumps(profile,ensure_ascii=False),'utf8')
        return duet_review.bind(project,row,plan,target=target)
