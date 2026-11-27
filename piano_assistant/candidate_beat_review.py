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
    # Use path to compute path.
    path=Path(row["path"])
    # Check file on duet review.
    duet_review.check_file(path,row["id"],"Candidate mix")
    return path


# Detect.
def detect(row):
    from scipy.signal import resample_poly
    from .beat_candidates import estimate_beats,SAMPLE_RATE
    # Use sound to compute path.
    path=sound(row)
    # Keep sound file on sf scoped to this block.
    with sf.SoundFile(path) as audio:
        if not 0<audio.frames/audio.samplerate<=480 or not 1<=audio.channels<=2:
            raise ValueError("unsupported audio")
        source_rate=audio.samplerate
        # Use mean to compute mono.
        mono=audio.read(dtype="float32",always_2d=True).mean(axis=1)
    # Use gcd to compute divisor.
    divisor=gcd(source_rate,SAMPLE_RATE)
    # Handle the case where source_rate != SAMPLE_RATE.
    if source_rate!=SAMPLE_RATE:
        # Use resample poly to compute mono.
        mono=resample_poly(mono,SAMPLE_RATE//divisor,source_rate//divisor)
    # Use estimate beats to compute result.
    result=estimate_beats(mono,SAMPLE_RATE)
    # Use next to compute tracked.
    tracked=next((c for c in result["candidates"] if c["id"]=="tracked"),None)
    # Exit early when result['status'] != 'candidate' or not tracked.
    if result["status"]!="candidate" or not tracked:
        return dict(bpm=None,pulse=None,status="weak")
    bpm=tracked["grid_draft"]["tempo_map"][0]["bpm"]
    # Read pulse from tracked['grid_draft']['origin_seconds'].
    pulse=tracked["grid_draft"]["origin_seconds"]
    if not MIN_BPM<=bpm<=MAX_BPM or not 0<=pulse<row["duration"]:
        return dict(bpm=None,pulse=None,status="weak")
    return dict(bpm=round(bpm,3),pulse=round(pulse,3),status="candidate")


def _number(value):
    # Reject this input when type(value) not in (int, float) or not isfinite(value).
    if type(value) not in (int,float) or not isfinite(value):
        raise ValueError("invalid timing")
    return float(value)


def beat_unit_scale(meter, unit, denominator=None, grouping=None):
    """Number of quarter notes per tap; legacy simple meters stay quarter-based."""
    # Handle the case where meter == 0.
    if meter==0:
        # Exit early when unit == 'quarter'.
        if unit=='quarter':
            return 1.
        raise ValueError('Invalid preview tap unit')
    # Choose den based on denominator is not None.
    den=denominator if denominator is not None else meters.denominator_for(meter,{})
    return meters.tap_scale(den,meters.definition(meter,den,grouping),unit)


def click_pattern(meter, unit, denominator=None, grouping=None):
    """Return quarter-note spacing and accent levels (downbeat=2, pulse=1)."""
    # Exit early when no meter.
    if not meter:
        return 1., (1,)
    # Choose den based on denominator is not None.
    den=denominator if denominator is not None else meters.denominator_for(meter,{})
    # Use definition on meters to compute groups.
    groups=meters.definition(meter,den,grouping)
    # Use tap scale on meters to compute pulse.
    pulse=meters.tap_scale(den,groups,unit)
    # Exit early when den != 8 or unit != 'eighth'.
    if den!=8 or unit!='eighth':
        return pulse,(2,) + (1,)*(len(groups)-1)
    # Snapshot levels as a tuple.
    levels=tuple(level for i,g in enumerate(groups) for level in [2 if not i else 1]+[0]*(g-1))
    return .5,levels


def parameters(row,settings,*,preview=False):
    # Use number to compute input bpm.
    input_bpm=_number(settings.get("bpm"))
    # Use number to compute downbeat.
    downbeat=_number(settings.get("first"))
    # Look up 'meter' on settings for meter.
    meter=settings.get("meter")
    # Look up 'pickup' on settings for pickup.
    pickup=settings.get("pickup",0)
    # Prepare denominator for this step.
    denominator=meters.denominator_for(meter,settings)
    if type(meter) is not int or (meter==0 and (not preview or denominator!=4)):
        raise ValueError('Invalid meter')
    # Choose groups based on meter.
    groups=meters.definition(meter,denominator,settings.get('grouping')) if meter else (1,)
    # Look up 'tap_unit' on settings for unit.
    unit=settings.get("tap_unit",meters.default_tap(denominator,groups))
    # Scale the value for bpm.
    bpm=input_bpm*beat_unit_scale(meter,unit,denominator,groups)
    if (not MIN_BPM<=bpm<=MAX_BPM or not 0<=downbeat<row["duration"]
            or type(pickup) is not int or not 0<=pickup<max(1,meter)):
        raise ValueError("invalid settings")
    # Divide to calculate quarter.
    quarter=60/bpm
    # Scale the value for pickup quarters.
    pickup_quarters=pickup*float(meters.unit_quarters(denominator))
    # Subtract to find left.
    left=downbeat-pickup_quarters*quarter
    # Reject this input when left < -0.02.
    if left<-.02:
        raise ValueError("pickup before recording")
    return bpm,downbeat,meter,pickup,max(0.,left)


def timing(row,settings):
    # Use parameters to compute bpm, first, meter, pickup, start.
    bpm,first,meter,pickup,start=parameters(row,settings)
    # Prepare denominator for this step.
    denominator=meters.denominator_for(meter,settings)
    # Use definition on meters to compute groups.
    groups=meters.definition(meter,denominator,settings.get('grouping'))
    # Look up 'tap_unit' on settings for unit.
    unit=settings.get('tap_unit',meters.default_tap(denominator,groups))
    # Divide to calculate period.
    period=60/bpm
    # Normalize end to a floating-point value.
    end=float(row["duration"])
    # Subtract to find span.
    span=end-start
    # Scale the value for pickup quarters.
    pickup_quarters=pickup*float(meters.unit_quarters(denominator))
    # Reject this input when span < period * (pickup_quarters + 1).
    if span<period*(pickup_quarters+1):
        raise ValueError("not enough music after first beat")
    # Divide to calculate pos.
    pos=span/period
    # Normalize whole to an integer.
    whole=int(floor(pos+1e-9))
    # Subtract to find fraction.
    fraction=pos-whole
    # Handle the case where fraction < 1 / 64.
    if fraction<1/64:
        # Combine the values for beats.
        beats=[start+k*period for k in range(whole)] + [end]
        tail=1.
    else:
        # Combine the values for beats.
        beats=[start+k*period for k in range(whole+1)] + [end]
        # Normalize tail to a floating-point value.
        tail=float(fraction)
    return dict(candidate=row["id"],song=candidate_score.candidate_identity(row),
                meter=meter,beats=beats,fifths=0,
                clock=dict(schema=SCHEMA,status="user_confirmed",bpm=settings["bpm"],first=first,
                           pickup=pickup,tail=tail,denominator=denominator,grouping=list(groups),tap_unit=unit))


# Validate profile.
def validate_profile(row,doc):
    # Look up 'clock' on doc for clock.
    clock=doc.get("clock")
    if not (isinstance(clock,dict) and clock.get("schema")==SCHEMA and clock.get("status")=="user_confirmed"):
        raise ValueError("invalid reviewed candidate timing")
    # Use timing to compute expected.
    expected=timing(row,dict(clock,meter=doc.get("meter")))
    # Look up 'beats' on doc for original.
    original=doc.get("beats")
    if (type(original) is not list or len(original)!=len(expected["beats"])
            or any(abs(_number(a)-b)>1e-6 for a,b in zip(original,expected["beats"]))
            or abs(_number(clock["tail"])-expected["clock"]["tail"])>1e-6):
        raise ValueError("candidate timing changed")
    return expected


def leading_guard(path,start):
    # Exit early when start < 0.021.
    if start<.021:
        return
    # Keep sound file on sf scoped to this block.
    with sf.SoundFile(path) as audio:
        # A few milliseconds of clock/sample rounding shouldn't force a fake pickup.
        for block in audio.blocks(frames=max(0,int((start-.02)*audio.samplerate)),
                                  blocksize=32768,dtype="float32",always_2d=True):
            # Reject this input when len(block) and float(np.max(np.abs(block))) > 10 ** (-47 / 20).
            if len(block) and float(np.max(np.abs(block)))>10**(-47/20):
                raise ValueError("audible notes before reviewed start")


# Render review.
def render_review(row,settings,target):
    # Use parameters to compute bpm, downbeat, meter, pickup, left.
    bpm,downbeat,meter,pickup,left=parameters(row,settings,preview=True)
    # Use sound to compute path.
    path=sound(row)
    # Take the largest value for start.
    start=max(0.,max(left,downbeat-2.))
    # Take the smallest value for length.
    length=min(12.,row["duration"]-start)
    # Reject this input when length < 0.2.
    if length<.2:
        raise ValueError("preview too short")
    # Keep sound file on sf scoped to this block.
    with sf.SoundFile(path) as source:
        # Read rate from source.
        rate=source.samplerate
        # Round the computed offset.
        offset=round(start*rate)
        # Seek on source.
        source.seek(offset)
        # Use read on source to compute dry.
        dry=source.read(round(length*rate),dtype="float32",always_2d=True)
    # Use copy on dry to compute wet.
    wet=dry.copy()
    # Divide to calculate origin.
    origin=offset/rate
    # Prepare denominator for this step.
    denominator=meters.denominator_for(meter,settings)
    # Choose groups based on meter.
    groups=meters.definition(meter,denominator,settings.get('grouping')) if meter else (1,)
    # Use click pattern to compute click step, accents.
    click_step, accents = click_pattern(meter,settings.get("tap_unit",meters.default_tap(denominator,groups)),denominator,groups)
    # Scale the value for period.
    period=60/bpm*click_step
    # Normalize first to an integer.
    first=int(floor((origin-downbeat)/period))
    # Process k from range(first, first + 2 + int(np.ceil(12 / period))).
    for k in range(first,first+2+int(np.ceil(12/period))):
        # Round the computed at.
        at=round(((downbeat+k*period)-origin)*rate)
        # Skip this entry when not 0 <= at < len(wet).
        if not 0<=at<len(wet):
            continue
        level=accents[k%len(accents)]
        # Handle the case where k < 0 or settings.get('accent', True) is not True.
        if k<0 or settings.get("accent",True) is not True:
            # Take the smallest value for level.
            level=min(level,1)
        # Take the smallest value for size.
        size=min(round(rate*.045),len(wet)-at)
        # Divide to calculate t.
        t=np.arange(size)/rate
        # Scale the value for wave.
        wave=([.055,.10,.16][level]*np.sin(2*np.pi*[770,930,1320][level]*t)*np.exp(-65*t))
        wet[at:at+size]+=wave[:,None]
    # Take the smallest value for gain.
    gain=min(1.,.98/max(.98,float(np.max(np.abs(wet))),float(np.max(np.abs(dry)))))
    # Write on sf.
    sf.write(target[0],dry*gain,rate,subtype="PCM_16")
    # Write on sf.
    sf.write(target[1],wet*gain,rate,subtype="PCM_16")
    return len(dry)/rate,origin


# Save review.
def save_review(project,row,old,settings,target):
    if not old or old.get("schema")!=candidate_score.SCHEMA or old.get("candidate")!=row["id"]:
        raise ValueError("no stems for this candidate")
    # Reject this input when settings.get('confirmed') is not True.
    if settings.get("confirmed") is not True:
        raise ValueError("confirmation required")
    # Use timing to compute new.
    new=timing(row,settings)
    previous=old.get("clock") or {}
    if (not old.get("timing_pending") and previous and old.get("meter")==new["meter"]
            and meters.denominator_for(old['meter'],previous)==new['clock']['denominator']
            and meters.definition(old['meter'],new['clock']['denominator'],previous.get('grouping'))==tuple(new['clock']['grouping'])
            and len(old.get("beats",[]))==len(new["beats"])
            and all(abs(_number(a)-b)<1e-7 for a,b in zip(old["beats"],new["beats"]))
            and abs(_number(previous["first"])-new["clock"]["first"])<1e-7):
        raise ValueError("candidate timing is unchanged")
    # Leading guard.
    leading_guard(sound(row),new["beats"][0])
    # Process stem from old['tracks'].values().
    for stem in old["tracks"].values():
        if stem.get("path") and stem.get("kind")=="isolated" and not stem.get("review"):
            # The mix guard alone can miss an early stem attack at low gain.
            leading_guard(Path(stem["path"]),new["beats"][0])
    # Use resolve on Path(target) to compute target.
    target=Path(target).resolve()
    if target==Path(project).resolve() or target.suffix.lower()!=".piano" or target.exists():
        raise ValueError("new project name required")
    # Look up 'fifths' on old for new['fifths'].
    new['fifths']=old.get('fifths',0)
    # Snapshot profile as a dict.
    profile=dict(old,**new,timing_pending=False)
    # Snapshot profile['tracks'] as a list.
    profile["tracks"]=list(old["tracks"].values())
    # Keep temporary directory scoped to this block.
    with TemporaryDirectory(dir=target.parent) as temp:
        # Divide to calculate plan.
        plan=Path(temp)/"review.json"
        # Write text on plan.
        plan.write_text(json.dumps(profile,ensure_ascii=False),"utf8")
        return duet_review.bind(project,row,plan,target=target)


def same_bar_settings(old,meter):
    """3/4 and 6/8 share a bar length; preserve the saved quarter clock."""
    # Look up 'meter' on old for current.
    current=old.get('meter')
    clock=old.get('clock') or {}
    if ({current,meter}!={3,6} or clock.get('schema')!=SCHEMA
            or clock.get('status')!='user_confirmed' or old.get('timing_pending')):
        raise ValueError('This score needs its beat settings reviewed separately')
    # Reject this input when meters.denominator_for(current, clock) != {3: 4, 6: 8}[current].
    if meters.denominator_for(current,clock)!={3:4,6:8}[current]:
        raise ValueError('This score does not use a compatible meter')
    # Look up 'tap_unit' on clock for old unit.
    old_unit=clock.get('tap_unit','dotted-quarter' if current==6 else 'quarter')
    # Choose new unit based on meter == 6.
    new_unit='dotted-quarter' if meter==6 else 'quarter'
    pickup=clock['pickup']
    # Reject this input when current == 6 and pickup % 2.
    if current==6 and pickup%2:
        raise ValueError('This pickup needs a separate beat review')
    return dict(confirmed=True,meter=meter,denominator={3:4,6:8}[meter],first=clock['first'],tap_unit=new_unit,
                bpm=clock['bpm']*beat_unit_scale(current,old_unit)/beat_unit_scale(meter,new_unit),
                pickup=(pickup*2 if meter==6 else pickup//2))


# Save same bar meter.
def save_same_bar_meter(project,row,old,meter,target):
    # Use same bar settings to compute settings.
    settings=same_bar_settings(old,meter)
    # Use timing to compute new.
    new=timing(row,settings)
    if (len(old['beats'])!=len(new['beats']) or any(abs(a-b)>1e-7 for a,b in zip(old['beats'],new['beats'])) or
            abs(old['clock']['tail']-new['clock']['tail'])>1e-7):
        raise ValueError('The saved timing does not match the proposed meter')
    # Use resolve on Path(target) to compute target.
    target=Path(target).resolve()
    if target==Path(project).resolve() or target.suffix.lower()!=".piano" or target.exists():
        raise ValueError('Choose a new project filename')
    # Snapshot profile as a dict.
    profile=dict(old,meter=meter,clock=new['clock'],tracks=list(old['tracks'].values()))
    # Keep temporary directory scoped to this block.
    with TemporaryDirectory(dir=target.parent) as temp:
        # Divide to calculate plan.
        plan=Path(temp)/'review.json'
        # Write text on plan.
        plan.write_text(json.dumps(profile,ensure_ascii=False),'utf8')
        return duet_review.bind(project,row,plan,target=target)
