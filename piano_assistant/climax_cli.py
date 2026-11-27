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
    # Use argument parser on argparse to compute parser.
    parser=argparse.ArgumentParser(description='Local editable climax arrangement (rule baseline)')
    # Add argument on parser.
    parser.add_argument('midi')
    # Add argument on parser.
    parser.add_argument('--piece',help='Existing piano analysis JSON with roles/confirmed grid')
    # Add argument on parser.
    parser.add_argument('--start',type=float,required=True)
    # Add argument on parser.
    parser.add_argument('--end',type=float,required=True)
    # Add argument on parser.
    parser.add_argument('--mood',choices=['auto','warm','tender','driving'],default='auto')
    # Add argument on parser.
    parser.add_argument('--generator',choices=['baseline','self-retrieval'],default='baseline',
                        help='Experimental self-retrieval is opt-in; no proven music-quality improvement')
    # Add argument on parser.
    parser.add_argument('--affect',help='Optional source-bound arrangement-affect-1 evidence JSON')
    # Add argument on parser.
    parser.add_argument('--out',required=True)
    # Add argument on parser.
    parser.add_argument('--render',action='store_true')
    # Add argument on parser.
    parser.add_argument('--base-audio',help='Optional original recording aligned with MIDI zero')
    # Use parse args on parser to compute args.
    args=parser.parse_args()
    # Use path to compute output.
    output=Path(args.out)
    # Handle the case where output.exists().
    if output.exists():
        # Error on parser.
        parser.error('Output must be a new directory')
    # Choose piece based on args.piece.
    piece=json.loads(Path(args.piece).read_text('utf-8-sig')) if args.piece else import_midi(args.midi)
    # Use bind source to compute source.
    source=bind_source(piece,Path(args.midi).read_bytes())
    # Handle the case where args.base_audio.
    if args.base_audio:
        # Use resolve to compute audio.
        audio=Path(args.base_audio).resolve()
        # Snapshot source['recording'] as a dict.
        source['recording']=dict(path=str(audio),sha256=digest(audio.read_bytes()),offset=0.)
    experiment=None
    # Handle the case where args.generator == 'self-retrieval'.
    if args.generator=='self-retrieval':
        # Handle the case where args.mood != 'auto'.
        if args.mood!='auto':parser.error('Experimental mode uses independent source-bound affect evidence, not warm/tender presets')
        from .arrangement_analysis import analyze
        from .arrangement_planner import plan
        from .arrangement_generation import MotifPlanGenerator
        # Choose evidence based on args.affect.
        evidence=json.loads(Path(args.affect).read_text('utf8')) if args.affect else None
        # Use plan to compute experiment.
        experiment=plan(source,analyze(source,args.start,args.end,evidence,progress=print),progress=print)
    else:
        # Handle the case where args.affect.
        if args.affect:parser.error('--affect requires --generator self-retrieval; baseline does not consume it')
        # Use generate on RuleClimaxGenerator() to compute doc.
        doc=RuleClimaxGenerator().generate(source,args.start,args.end,args.mood,progress=print)
    # Mkdir on parent.
    output.parent.mkdir(parents=True,exist_ok=True)
    # Keep temporary directory on tempfile scoped to this block.
    with tempfile.TemporaryDirectory(prefix='.climax-cli-',dir=output.parent) as tmp:
        # Use path to compute folder.
        folder=Path(tmp)
        # Use the available experiment.
        if experiment is not None:
            # Atomic create.
            atomic_create(folder/'plan.json',canonical(experiment))
            # Use generate on MotifPlanGenerator() to compute doc.
            doc=MotifPlanGenerator().generate(source,experiment,progress=print)
        # Atomic create.
        atomic_create(folder/'arrangement.climax.json',canonical(doc))
        # Atomic create.
        atomic_create(folder/'arrangement.mid',export_bytes(doc))
        # Use import arranged midi to compute restored.
        restored=import_arranged_midi(folder/'arrangement.mid')
        # Reject this input when len(restored['tracks']) != len(doc['tracks']).
        if len(restored['tracks'])!=len(doc['tracks']):
            raise ValueError('Roundtrip failed')
        # Handle the case where args.render.
        if args.render:
            # Render comparison.
            render_comparison(doc,folder/'audio',base_audio=args.base_audio,progress=print)
        # Rename on os.
        os.rename(folder,output)
    print(json.dumps(dict(output=str(output.resolve()),tracks=len(doc['tracks']),
                         notes=sum(len(t['notes']) for t in doc['tracks']),listening='not_reviewed'),ensure_ascii=True))


# Handle the case where __name__ == '__main__'.
if __name__=='__main__':
    # Main.
    main()
