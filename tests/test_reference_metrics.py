import copy
import pytest
from scripts.reference_metrics import score


def inputs():
    notes = [{'id':'a','pitch':60,'start':1.,'end':2.,'velocity':80},
             {'id':'b','pitch':64,'start':3.,'end':4.,'velocity':80}]
    reference = {'status':'reviewed','reviewer':'test fixture only','coverage':'all_notes_in_window',
                 'unresolved_count':0,'clip_sha256':'test','window_seconds':[0,5], 'notes':copy.deepcopy(notes),
                 'offsets_reviewed':True,'offset_semantics':'key_release'}
    estimate = {'schema_version':'1.0','duration_seconds':5,'source':{'sha256':'test'},
                'engine':{'capabilities':{'offset_semantics':'key_release'}},'notes':notes}
    return reference, estimate


def test_duplicate_does_not_match_twice():
    ref,est = inputs()
    est['notes'].append(dict(est['notes'][0],id='duplicate'))
    result = score(ref,est)
    assert result['onset']['matched'] == 2
    assert result['onset']['precision'] == pytest.approx(2/3)
    assert len(result['extra_or_wrong_pitch_estimate_ids']) == 1


def test_missing_and_wrong_pitch_not_hidden_by_error_stats():
    ref,est = inputs()
    est['notes'][1]['pitch'] = 65
    result = score(ref,est)
    assert result['onset']['recall'] == .5
    assert result['onset_absolute_error_matched_only']['count'] == 1
    assert result['missed_or_wrong_pitch_reference_ids'] == ['b']
    assert len(result['possible_pitch_substitutions']) == 1


@pytest.mark.parametrize('field,value',[('status','draft'),('reviewer',''),('unresolved_count',1),('clip_sha256','wrong'),('coverage','partial')])
def test_unreviewed_or_wrong_source_rejected(field,value):
    ref,est = inputs()
    ref[field] = value
    with pytest.raises(ValueError):
        score(ref,est)


def test_offset_semantics_and_error():
    ref,est = inputs()
    est['notes'][0]['end'] = 2.5
    result = score(ref,est)
    assert result['onset']['f1'] == 1
    assert result['offset']['f1'] == .5
    ref['offset_semantics'] = 'acoustic_end'
    assert score(ref,est)['offset'] is None


@pytest.mark.parametrize('empty_ref,empty_est',[(True,False),(False,True),(True,True)])
def test_empty_sets_do_not_invent_accuracy(empty_ref,empty_est):
    ref,est = inputs()
    if empty_ref: ref['notes'] = []
    if empty_est: est['notes'] = []
    assert score(ref,est)['onset']['f1'] == 0


def test_window_and_onset_threshold():
    ref,est = inputs()
    ref['window_seconds'] = [0,3]
    ref['notes'] = ref['notes'][:1]
    est['notes'][0]['start'] = 1.05
    assert score(ref,est)['onset']['matched'] == 1
    est['notes'][0]['start'] = 1.051
    assert score(ref,est)['onset']['matched'] == 0


def test_nan_reference_rejected():
    ref,est = inputs()
    ref['notes'][0]['start'] = float('nan')
    with pytest.raises(ValueError): score(ref,est)
