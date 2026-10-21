from copy import deepcopy
from piano_assistant.expression_evidence import expression_evidence, compare_expression, pacing


def note(ident,pitch,start,end):
    return dict(id=ident,pitch=pitch,start=start,end=end,velocity=60)


def test_attack_groups_do_not_invent_bpm_or_melody_and_are_nonmutating():
    piece=dict(duration_seconds=8.,notes=[note('a',48,0,2),note('b',60,.03,2),
                                        note('c',72,2,3),note('d',70,4,5)],
               annotations={'notes':[{'note_id':'b','role':{'status':'candidate','value':'melody'}},
                                     {'note_id':'c','role':{'status':'user_confirmed','value':'melody'}}]})
    original=deepcopy(piece)
    result=expression_evidence(piece,0,8)
    assert result['local_views']['all_notes']['attack_groups']==3
    assert result['local_views']['all_notes']['group_interval_seconds']['median']==2
    assert result['local_views']['user_labelled_melody_notes']['note_attacks']==1
    assert result['tempo_status']=='unknown'
    assert piece==original
    assert pacing([],0,1)['group_interval_seconds'] is None


def test_comparison_exposes_quick_fill_without_aesthetic_verdict_or_changed_split():
    source=dict(duration_seconds=12.,notes=[note('a',48,3,6),note('b',72,3,5),note('c',72,7,8)])
    target=deepcopy(source)
    target['notes'] += [note('x',74,5.5,5.6),note('y',76,5.65,5.75),note('z',74,5.8,5.9)]
    before=deepcopy((source,target))
    result=compare_expression(source,target)
    assert result['added_ids']==['x','y','z']
    upper=result['local_comparisons'][0]['views']['upper_register_proxy']
    assert upper['before']['attack_groups']==1
    assert upper['after']['attack_groups']==4
    assert upper['after']['group_interval_seconds']['min'] < .16
    assert result['musical_verdict'].startswith('requires listening')
    assert (source,target)==before
    assert compare_expression(source,source)['local_comparisons']==[]
