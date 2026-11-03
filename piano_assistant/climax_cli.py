"""Developer entry: python -m piano_assistant.climax_cli INPUT.mid --start S --end E --out NEW_DIR."""
import argparse
import json
from pathlib import Path
import os
import tempfile

from .climax import RuleClimaxGenerator, bind_source, canonical, digest
from .climax_midi import atomic_create, export_bytes, import_arranged_midi
from .climax_render import render_comparison
from .midi_io import import_midi


def main():
    parser=argparse.ArgumentParser(description='Local editable climax arrangement (rule baseline)')
    parser.add_argument('midi')
    parser.add_argument('--piece',help='Existing piano analysis JSON with roles/confirmed grid')
    parser.add_argument('--start',type=float,required=True)
    parser.add_argument('--end',type=float,required=True)
    parser.add_argument('--mood',choices=['auto','warm','tender','driving'],default='auto')
    parser.add_argument('--generator',choices=['baseline','self-retrieval'],default='baseline',
                        help='Experimental self-retrieval is opt-in; no proven music-quality improvement')
    parser.add_argument('--affect',help='Optional source-bound arrangement-affect-1 evidence JSON')
    parser.add_argument('--out',required=True)
    parser.add_argument('--render',action='store_true')
    parser.add_argument('--base-audio',help='Optional original recording aligned with MIDI zero')
    args=parser.parse_args()
    output=Path(args.out)
    if output.exists():
        parser.error('Output must be a new directory')
    piece=json.loads(Path(args.piece).read_text('utf-8-sig')) if args.piece else import_midi(args.midi)
    source=bind_source(piece,Path(args.midi).read_bytes())
    if args.base_audio:
        audio=Path(args.base_audio).resolve()
        source['recording']=dict(path=str(audio),sha256=digest(audio.read_bytes()),offset=0.)
    experiment=None
    if args.generator=='self-retrieval':
        if args.mood!='auto':parser.error('Experimental mode uses independent source-bound affect evidence, not warm/tender presets')
        from .arrangement_analysis import analyze
        from .arrangement_planner import plan
        from .arrangement_generation import MotifPlanGenerator
        evidence=json.loads(Path(args.affect).read_text('utf8')) if args.affect else None
        experiment=plan(source,analyze(source,args.start,args.end,evidence,progress=print),progress=print)
    else:
        if args.affect:parser.error('--affect requires --generator self-retrieval; baseline does not consume it')
        doc=RuleClimaxGenerator().generate(source,args.start,args.end,args.mood,progress=print)
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.climax-cli-',dir=output.parent) as tmp:
        folder=Path(tmp)
        if experiment is not None:
            atomic_create(folder/'plan.json',canonical(experiment))
            doc=MotifPlanGenerator().generate(source,experiment,progress=print)
        atomic_create(folder/'arrangement.climax.json',canonical(doc))
        atomic_create(folder/'arrangement.mid',export_bytes(doc))
        restored=import_arranged_midi(folder/'arrangement.mid')
        if len(restored['tracks'])!=len(doc['tracks']):
            raise ValueError('Roundtrip failed')
        if args.render:
            render_comparison(doc,folder/'audio',base_audio=args.base_audio,progress=print)
        os.rename(folder,output)
    print(json.dumps(dict(output=str(output.resolve()),tracks=len(doc['tracks']),
                         notes=sum(len(t['notes']) for t in doc['tracks']),listening='not_reviewed'),ensure_ascii=True))


if __name__=='__main__':
    main()
