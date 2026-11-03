"""Use verified-access Suno ending analysis as a contour/form reference.

No literal melody/phrase transfer: original sample-derived rhythm and S9's
accompaniment remain; upper-register arch, softer answering crest and broken
final descent are compositional interpretations of the reference observations.
"""
import json
from pathlib import Path

import numpy as np
import soundfile as sf

import build_a3_melody_development_v10 as builder

ROOT=Path(__file__).resolve().parents[1]
REFERENCE=ROOT/'work/symbolic-model-benchmark/suno-ending-reference/official'
OUT=ROOT/'work/symbolic-model-benchmark/aria-a3-suno-reference-v11'

MELODY=[
    # Rise through chord-tone leaps, ending in a higher B5 crest.
    (0,71,4,68),(4,75,1,71),(5,78,1,69),
    (6,80,2,72),(8,78,2,68),(10,83,2,74),
    (12,82,3,68),(15,80,1,65),(16,75,4,64),
    (20,76,3.25,61),
    # Answer from higher register with a softer C#6 crest. Same phrase breath.
    (26,80,2,64),(28,83,2,68),(30,85,4,69),(34,82,2,64),
    (36,83,3,63),(39,82,1,60),(40,78,2,59),
    # Broken descent to the sample's G# gravity, progressively quieter.
    (42,80,3,60),(45,75,1,57),(46,71,2,55),(48,68,6,51),
]


def observations():
    analysis=json.loads((REFERENCE/'ending-analysis.json').read_text(encoding='utf-8'))
    piece=json.loads((REFERENCE/'transcription/piece.json').read_text(encoding='utf-8'))
    offset=analysis['excerpt_start_seconds']
    # Explicit annotations, checked against actual transcribed note events.
    selected=[(110.275,75),(110.762,76),(111.219,78),(111.666,80),
              (112.104,82),(112.573,83),(113.035,82),(113.500,80),
              (115.868,87),(116.354,85),(116.842,83),(117.371,82),
              (118.420,83),(118.956,85),(119.716,80),
              (120.258,68),(120.533,75),(120.884,80),(121.208,75)]
    found=[]
    for time,pitch in selected:
        n=min((n for n in piece['notes'] if n['pitch']==pitch),
              key=lambda n:abs(offset+n['start']-time))
        assert abs(offset+n['start']-time)<.08
        found.append(dict(source_time=offset+n['start'],pitch=pitch,
                          duration=n['end']-n['start'],velocity=n['velocity']))
    short=sum(n['duration']<.1 for n in found)
    return dict(source_file=json.loads((REFERENCE/'provenance.json').read_text())['source'],
        source_sha256=json.loads((REFERENCE/'provenance.json').read_text())['sha256'],
        reference_window_seconds=[105,128],annotated_candidate_top_line=found,
        observations=[
            'Candidate top line ascends D#5 to B5 over 110.28-112.57 s, then returns downward.',
            'A later D#6 crest around 115.87 s begins another descending/answering wave.',
            'Around 119.72-121.21 s, G# and D# attacks move between registers before the final decay.',
            'Audio RMS falls across the last approximately 20 s; this is measured on the original waveform.'
        ],
        adaptation=['Write a different initial chord-tone rise and a softer second crest.',
                    'Keep S9 harmony, shared sample pulse and phrase rest.',
                    'Use a progressively quieter broken descent to G#, without pasting the Suno melody.'],
        short_transcribed_notes_count=short,
        limitations=['Automatic voice assignment is not aurally verified.',
                     'Very short modeled note releases are not trusted as written staccato durations.',
                     'This adapts register/phrase gestures, not the entire Suno arrangement or audio production.'])


def main():
    obs=observations()
    manifest=builder.build(MELODY,OUT,'S11',
        'Suno-informed higher register, two unequal crests, quieter second answer and broken-register release; original sample pulse and S9 accompaniment retained',obs)
    # Preserve the supplied stereo recording in the listening reference.
    source=Path(obs['source_file'])
    x,sr=sf.read(source,always_2d=True)
    x=x[round(105*sr):round(128*sr)]
    # Only one constant listening gain, not an artificial fade or compression.
    y,yr=sf.read(OUT/'A3-S11-changed-from-158s.wav',always_2d=True)
    desired=float(np.sqrt(np.mean(y*y)))
    gain=min(desired/float(np.sqrt(np.mean(x*x))),.9/float(np.max(abs(x))))
    ref=OUT/'Suno-reference-105-128s.wav'
    sf.write(ref,x*gain,sr,subtype='PCM_16')
    # Include the previous S10 separately with its existing comparison gain.
    prior=ROOT/'work/symbolic-model-benchmark/aria-a3-melody-development-v10/A3-S10-melody-development-full.wav'
    prior_context=OUT/'A3-S10-context-from-145s.wav'
    builder.audio.crop(prior,prior_context,145,None)
    y,yr=sf.read(prior_context,always_2d=True)
    sf.write(prior_context,y*manifest['audition_gain'],yr,subtype='PCM_16')
    for p in (ref,prior_context):
        manifest['files'][p.name]=dict(sha256=builder.audio.sha256(p),**builder.audio.wav_stats(p))
    manifest['reference_listening_constant_gain']=gain
    assert all(0<info['peak']<.95 for info in manifest['files'].values() if 'peak' in info)
    (OUT/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    (REFERENCE/'observations.json').write_text(json.dumps(obs,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Reference + S10 comparison exported; all files remain separate.')


if __name__=='__main__':main()
