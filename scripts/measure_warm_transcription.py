"""Isolated timing experiment: retain one model for two passes of identical audio."""
import argparse
from pathlib import Path
import sys
import time
from importlib.metadata import version

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from piano_assistant.model import write_json, sha256


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--backend', required=True, choices=['basic-pitch','transkun'])
    parser.add_argument('--decoded', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    record = {'backend':args.backend,'decoded_sha256':sha256(args.decoded),
              'scope':'model-only experiment, no source decode/analysis/export/generation/render',
              'state':'running','passes':[]}
    started = time.perf_counter()
    try:
        if args.backend == 'basic-pitch':
            from basic_pitch import FilenameSuffix, build_icassp_2022_model_path
            from basic_pitch.inference import Model, predict
            model_path = build_icassp_2022_model_path(FilenameSuffix.onnx)
            model = Model(model_path)
            def infer():
                _,_,events = predict(str(args.decoded),model,onset_threshold=.5,frame_threshold=.3,
                    minimum_note_length=90,minimum_frequency=27.5,maximum_frequency=4187,multiple_pitch_bends=False)
                return [[float(e[0]),float(e[1]),int(e[2]),float(e[3])] for e in events]
        else:
            import torch
            import transkun
            import moduleconf
            import soundfile as sf
            package = Path(transkun.__file__).parent
            model_path = package / 'pretrained/2.0.pt'
            conf = moduleconf.parseFromFile(str(package / 'pretrained/2.0.conf'))['Model']
            torch.set_num_threads(4)
            model = conf.module.TransKun(conf=conf.config).to('cpu')
            checkpoint = torch.load(str(model_path),map_location='cpu',weights_only=False)
            model.load_state_dict(checkpoint.get('best_state_dict',checkpoint.get('state_dict')),strict=True)
            model.eval()
            samples,sr = sf.read(args.decoded,dtype='float32',always_2d=True)
            if sr != model.fs: raise ValueError('Unexpected sample rate')
            def infer():
                with torch.inference_mode():
                    events = model.transcribe(torch.from_numpy(samples),discardSecondHalf=False)
                return [[float(e.start),float(e.end),int(e.pitch),int(e.velocity),bool(e.hasOnset),bool(e.hasOffset)] for e in events]
        record['imports_model_load_input_seconds'] = time.perf_counter()-started
        record['model_sha256'] = sha256(model_path)
        record['version'] = version(args.backend)
        for index in range(2):
            stamp = time.perf_counter()
            raw = infer()
            elapsed = time.perf_counter()-stamp
            path = args.out / ('pass-%d-events.json' % index)
            write_json(path,raw)
            record['passes'].append({'index':index,'state':'first_inference' if index == 0 else 'same_loaded_model_warm',
                                     'seconds':elapsed,'raw_event_count':len(raw),'raw_sha256':sha256(path)})
            write_json(args.out / 'timing.json',record)
        record['raw_equal'] = record['passes'][0]['raw_sha256'] == record['passes'][1]['raw_sha256']
        record['state'] = 'complete'
    except Exception as exc:
        record.update(state='failed',error=repr(exc))
        raise
    finally:
        record['wall_seconds'] = time.perf_counter()-started
        write_json(args.out / 'timing.json',record)


if __name__ == '__main__':
    main()
