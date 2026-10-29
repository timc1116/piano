"""Atomic whole-candidate adoption and concrete listening feedback records."""

from copy import deepcopy
from datetime import datetime, timezone
import math
import re

from .candidates import apply_candidate, digest
from .constraints import source_reference
from .model import validate_piece
from .protection import validate_transition


FEEDBACK_VERDICTS = ('keep', 'needs_changes', 'reject')


def adoption_plan(parent, candidate):
    return {
        'version': '1',
        'kind': 'candidate_adoption',
        'source': source_reference(parent),
        'candidate_version_id': candidate['version_id'],
    }


def apply_adoption(parent, candidate, plan):
    """Rebuild a candidate from its plan, then make a distinct working version."""
    if (not isinstance(plan, dict) or set(plan) != {
            'version', 'kind', 'source', 'candidate_version_id'}
            or plan['version'] != '1' or plan['kind'] != 'candidate_adoption'
            or plan['source'] != source_reference(parent)
            or plan['candidate_version_id'] != candidate.get('version_id')):
        raise ValueError('Invalid candidate adoption plan')
    if candidate.get('parent_version') != parent.get('version_id'):
        raise ValueError('Candidate parent is not the current working version')
    candidate_plan = candidate.get('candidate', {}).get('plan')
    if not candidate_plan:
        raise ValueError('Candidate plan is missing')
    # Re-run every dependency group and every independent subset.  The stored
    # candidate is evidence, never an arbitrary replacement piece.
    rebuilt = apply_candidate(parent, candidate_plan, check_subsets=True)
    if rebuilt != candidate:
        raise ValueError('Candidate no longer matches its validated plan')
    result = deepcopy(rebuilt)
    result.pop('candidate')
    result['adoption'] = {'plan': deepcopy(plan)}
    result['parent_version'] = parent['version_id']
    result['version_id'] = 'adoption-' + digest({
        'parent': parent, 'candidate': candidate['version_id'], 'plan': plan})[:20]
    validate_piece(result)
    return validate_transition(parent, result)


def feedback_record(candidate, verdict, comment, interval, revision, recorded_at=None):
    if verdict not in FEEDBACK_VERDICTS:
        raise ValueError('Invalid candidate feedback verdict')
    if not isinstance(comment, str) or not comment.strip() or len(comment) > 4000:
        raise ValueError('Candidate feedback needs a concrete comment')
    if not isinstance(revision, int) or revision < 1:
        raise ValueError('Invalid candidate feedback revision')
    if (not isinstance(interval, dict) or set(interval) != {'start', 'end'}
            or type(interval['start']) not in (int, float)
            or type(interval['end']) not in (int, float)
            or not math.isfinite(interval['start']) or not math.isfinite(interval['end'])
            or not 0 <= interval['start'] < interval['end'] <= candidate['duration_seconds']):
        raise ValueError('Invalid candidate feedback interval')
    stamp = recorded_at or datetime.now(timezone.utc).isoformat()
    if not isinstance(stamp, str) or not stamp or len(stamp) > 80:
        raise ValueError('Invalid candidate feedback time')
    ident = 'feedback-' + digest({
        'candidate': candidate['version_id'], 'verdict': verdict,
        'comment': comment.strip(), 'interval': interval,
        'revision': revision, 'recorded_at': stamp})[:20]
    if not re.fullmatch(r'feedback-[a-f0-9]{20}', ident):
        raise ValueError('Invalid candidate feedback ID')
    return {
        'version': '1', 'id': ident,
        'candidate_version_id': candidate['version_id'],
        'candidate_parent_version': candidate['parent_version'],
        'verdict': verdict, 'comment': comment.strip(),
        'interval': deepcopy(interval), 'recorded_at': stamp,
        'revision': revision,
    }


def validate_feedback(record, candidate):
    if not isinstance(record, dict) or set(record) != {
            'version', 'id', 'candidate_version_id', 'candidate_parent_version',
            'verdict', 'comment', 'interval', 'recorded_at', 'revision'}:
        raise ValueError('Invalid saved candidate feedback')
    expected = feedback_record(
        candidate, record['verdict'], record['comment'], record['interval'],
        record['revision'], record['recorded_at'])
    if expected != record or record['candidate_parent_version'] != candidate['parent_version']:
        raise ValueError('Saved candidate feedback does not match its candidate')
    return record


def regeneration_intent(candidate, feedback):
    """Create editable intent text only; this function never calls a provider."""
    validate_feedback(feedback, candidate)
    strategy = candidate['candidate']['plan']['slot']['strategy']
    return (
        '基于我对上一版候选的具体试听反馈继续，但不要自动采用上一版。\n'
        '上一版策略：%s\n试听范围：%.3f–%.3f 秒\n结论：%s\n具体反馈：%s\n'
        '请从当前工作版本重新提出完整候选，保持现有范围、锁和依赖组；只针对反馈中指出的问题改进，'
        '不要臆测未提及的听感，也不要复用已经耗尽的调用授权。'
    ) % (strategy, feedback['interval']['start'], feedback['interval']['end'],
         feedback['verdict'], feedback['comment'])
