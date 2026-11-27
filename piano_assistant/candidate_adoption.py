"""Atomic candidate adoption, group decisions, and listening feedback."""

from copy import deepcopy
from datetime import datetime, timezone
import math
import re

from .candidates import apply_candidate, digest
from .constraints import source_reference
from .model import validate_piece
from .protection import validate_transition


FEEDBACK_VERDICTS = ('keep', 'needs_changes', 'reject')
GROUP_DECISIONS = ('accept', 'reject')


def adoption_plan(parent, candidate):
    """Create the minimal reference linking a candidate to its current parent."""
    return {
        'version': '1',
        'kind': 'candidate_adoption',
        'source': source_reference(parent),
        'candidate_version_id': candidate['version_id'],
    }


# Apply adoption.
def apply_adoption(parent, candidate, plan):
    """Rebuild a candidate from its plan, then make a distinct working version.

    Reconstruction is the stale-state guard: adoption compares the replayed
    piece with the archived candidate and rejects silent drift before creating
    a new parent/child version relationship.
    """
    if (not isinstance(plan, dict) or set(plan) != {
            'version', 'kind', 'source', 'candidate_version_id'}
            or plan['version'] != '1' or plan['kind'] != 'candidate_adoption'
            or plan['source'] != source_reference(parent)
            or plan['candidate_version_id'] != candidate.get('version_id')):
        raise ValueError('Invalid candidate adoption plan')
    # Reject this input when candidate.get('parent_version') != parent.get('version_id').
    if candidate.get('parent_version') != parent.get('version_id'):
        raise ValueError('Candidate parent is not the current working version')
    # Look up 'plan' on candidate.get('candidate', {}) for candidate plan.
    candidate_plan = candidate.get('candidate', {}).get('plan')
    # Reject this input when no candidate plan.
    if not candidate_plan:
        raise ValueError('Candidate plan is missing')
    # Re-run every dependency group and every independent subset.  The stored
    # candidate is evidence, never an arbitrary replacement piece.
    rebuilt = apply_candidate(parent, candidate_plan, check_subsets=True)
    # Reject this input when rebuilt != candidate.
    if rebuilt != candidate:
        raise ValueError('Candidate no longer matches its validated plan')
    # Use deepcopy to compute result.
    result = deepcopy(rebuilt)
    # Pop on result.
    result.pop('candidate')
    result['adoption'] = {'plan': deepcopy(plan)}
    result['parent_version'] = parent['version_id']
    # Combine the values for result['version_id'].
    result['version_id'] = 'adoption-' + digest({
        'parent': parent, 'candidate': candidate['version_id'], 'plan': plan})[:20]
    # Validate piece.
    validate_piece(result)
    return validate_transition(parent, result)


# Group decision plan.
def group_decision_plan(parent, candidate, accepted_group_ids):
    """Build a complete, canonical accept/reject decision for every group.

    The plan preserves original group order and supplies an explicit rejection
    for omitted groups, which makes partial adoption deterministic and auditable.
    """
    # Use get to compute groups.
    groups = candidate.get('candidate', {}).get('plan', {}).get('slot', {}).get('groups')
    # Reject this input when not isinstance(groups, list) or not groups.
    if not isinstance(groups, list) or not groups:
        raise ValueError('Candidate dependency groups are missing')
    if (not isinstance(accepted_group_ids, list)
            or any(not isinstance(value, str) for value in accepted_group_ids)
            or len(set(accepted_group_ids)) != len(accepted_group_ids)):
        raise ValueError('Accepted candidate group IDs must be a unique list')
    # Collect the selected entries as known.
    known = [group['id'] for group in groups]
    # Reject this input when not set(accepted_group_ids) <= set(known).
    if not set(accepted_group_ids) <= set(known):
        raise ValueError('Unknown candidate dependency group')
    # Snapshot accepted as a set.
    accepted = set(accepted_group_ids)
    return {
        'version': '1',
        'kind': 'candidate_group_decision',
        'source': source_reference(parent),
        'candidate_version_id': candidate['version_id'],
        'decisions': [
            {'group_id': ident, 'decision': 'accept' if ident in accepted else 'reject'}
            for ident in known
        ],
    }


# Validate group decision.
def _validate_group_decision(parent, candidate, plan):
    if (not isinstance(plan, dict) or set(plan) != {
            'version', 'kind', 'source', 'candidate_version_id', 'decisions'}
            or plan['version'] != '1' or plan['kind'] != 'candidate_group_decision'
            or plan['source'] != source_reference(parent)
            or plan['candidate_version_id'] != candidate.get('version_id')):
        raise ValueError('Invalid candidate group decision plan')
    # Reject this input when candidate.get('parent_version') != parent.get('version_id').
    if candidate.get('parent_version') != parent.get('version_id'):
        raise ValueError('Candidate parent is not the current working version')
    # Look up 'plan' on candidate.get('candidate', {}) for candidate plan.
    candidate_plan = candidate.get('candidate', {}).get('plan')
    # Reject this input when no candidate plan.
    if not candidate_plan:
        raise ValueError('Candidate plan is missing')
    # First revalidate the complete archived candidate.  A selected subset is
    # never allowed to hide a damaged or stale omitted group.
    rebuilt = apply_candidate(parent, candidate_plan, check_subsets=True)
    # Reject this input when rebuilt != candidate.
    if rebuilt != candidate:
        raise ValueError('Candidate no longer matches its validated plan')
    groups = candidate_plan['slot']['groups']
    # Collect the selected entries as expected ids.
    expected_ids = [group['id'] for group in groups]
    decisions = plan['decisions']
    if (not isinstance(decisions, list) or len(decisions) != len(groups)
            or any(not isinstance(row, dict) or set(row) != {'group_id', 'decision'}
                   for row in decisions)
            or [row['group_id'] for row in decisions] != expected_ids
            or any(row['decision'] not in GROUP_DECISIONS for row in decisions)):
        raise ValueError('Every dependency group needs one ordered accept/reject decision')
    return candidate_plan, groups


# Apply group decision.
def apply_group_decision(parent, candidate, plan):
    """Apply all accepted complete groups together, or return None for reject-all.

    Accepted groups form one atomic result; a reject-all decision is a no-op
    rather than a synthetic empty piece.  The selected replay still repeats
    subset validation, so acceptance does not bypass the candidate invariants.
    """
    # Use validate group decision to compute candidate plan, groups.
    candidate_plan, groups = _validate_group_decision(parent, candidate, plan)
    # Index the selected entries as decisions.
    decisions = {row['group_id']: row['decision'] for row in plan['decisions']}
    # Collect the selected entries as accepted.
    accepted = [deepcopy(group) for group in groups
                if decisions[group['id']] == 'accept']
    # Exit early when no accepted.
    if not accepted:
        return None
    # Use deepcopy to compute selected plan.
    selected_plan = deepcopy(candidate_plan)
    selected_plan['slot']['groups'] = accepted
    # Use apply candidate to compute rebuilt.
    rebuilt = apply_candidate(parent, selected_plan, check_subsets=True)
    # Use deepcopy to compute result.
    result = deepcopy(rebuilt)
    # Pop on result.
    result.pop('candidate')
    result['adoption'] = {'plan': deepcopy(plan)}
    result['parent_version'] = parent['version_id']
    # Combine the values for result['version_id'].
    result['version_id'] = 'group-adoption-' + digest({
        'parent': parent, 'candidate': candidate['version_id'], 'plan': plan})[:20]
    # Validate piece.
    validate_piece(result)
    return validate_transition(parent, result)


# Group decision record.
def group_decision_record(candidate, plan, revision, result_version_id,
                          recorded_at=None):
    """Build an auditable decision row whose ID fingerprints all decision inputs."""
    # Reject this input when not isinstance(revision, int) or revision < 1.
    if not isinstance(revision, int) or revision < 1:
        raise ValueError('Invalid candidate group decision revision')
    if result_version_id is not None and (not isinstance(result_version_id, str)
                                          or not result_version_id):
        raise ValueError('Invalid candidate group decision result')
    stamp = recorded_at or datetime.now(timezone.utc).isoformat()
    # Reject this input when not isinstance(stamp, str) or not stamp or len(stamp) > 80.
    if not isinstance(stamp, str) or not stamp or len(stamp) > 80:
        raise ValueError('Invalid candidate group decision time')
    # Combine the values for ident.
    ident = 'group-decision-' + digest({
        'candidate': candidate['version_id'], 'plan': plan, 'revision': revision,
        'result_version_id': result_version_id, 'recorded_at': stamp})[:20]
    return {
        'version': '1', 'id': ident,
        'candidate_version_id': candidate['version_id'],
        'candidate_parent_version': candidate['parent_version'],
        'plan': deepcopy(plan), 'revision': revision,
        'result_version_id': result_version_id, 'recorded_at': stamp,
    }


# Validate group decision record.
def validate_group_decision_record(record, parent, candidate):
    """Recompute a stored group decision and verify its parent/candidate binding."""
    if not isinstance(record, dict) or set(record) != {
            'version', 'id', 'candidate_version_id', 'candidate_parent_version',
            'plan', 'revision', 'result_version_id', 'recorded_at'}:
        raise ValueError('Invalid saved candidate group decision')
    # Validate group decision.
    _validate_group_decision(parent, candidate, record['plan'])
    # Use group decision record to compute expected.
    expected = group_decision_record(
        candidate, record['plan'], record['revision'], record['result_version_id'],
        record['recorded_at'])
    if expected != record or record['candidate_parent_version'] != parent['version_id']:
        raise ValueError('Saved group decision does not match its candidate')
    return record


def feedback_record(candidate, verdict, comment, interval, revision, recorded_at=None):
    """Create a bounded, time-scoped listening record; feedback is not adoption."""
    # Reject this input when verdict not in FEEDBACK_VERDICTS.
    if verdict not in FEEDBACK_VERDICTS:
        raise ValueError('Invalid candidate feedback verdict')
    if not isinstance(comment, str) or not comment.strip() or len(comment) > 4000:
        raise ValueError('Candidate feedback needs a concrete comment')
    # Reject this input when not isinstance(revision, int) or revision < 1.
    if not isinstance(revision, int) or revision < 1:
        raise ValueError('Invalid candidate feedback revision')
    if (not isinstance(interval, dict) or set(interval) != {'start', 'end'}
            or type(interval['start']) not in (int, float)
            or type(interval['end']) not in (int, float)
            or not math.isfinite(interval['start']) or not math.isfinite(interval['end'])
            or not 0 <= interval['start'] < interval['end'] <= candidate['duration_seconds']):
        raise ValueError('Invalid candidate feedback interval')
    stamp = recorded_at or datetime.now(timezone.utc).isoformat()
    # Reject this input when not isinstance(stamp, str) or not stamp or len(stamp) > 80.
    if not isinstance(stamp, str) or not stamp or len(stamp) > 80:
        raise ValueError('Invalid candidate feedback time')
    # Combine the values for ident.
    ident = 'feedback-' + digest({
        'candidate': candidate['version_id'], 'verdict': verdict,
        'comment': comment.strip(), 'interval': interval,
        'revision': revision, 'recorded_at': stamp})[:20]
    # Reject this input when not re.fullmatch('feedback-[a-f0-9]{20}', ident).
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


# Validate feedback.
def validate_feedback(record, candidate):
    """Rebuild the expected feedback schema to detect edits or stale candidate links."""
    if not isinstance(record, dict) or set(record) != {
            'version', 'id', 'candidate_version_id', 'candidate_parent_version',
            'verdict', 'comment', 'interval', 'recorded_at', 'revision'}:
        raise ValueError('Invalid saved candidate feedback')
    # Use feedback record to compute expected.
    expected = feedback_record(
        candidate, record['verdict'], record['comment'], record['interval'],
        record['revision'], record['recorded_at'])
    if expected != record or record['candidate_parent_version'] != candidate['parent_version']:
        raise ValueError('Saved candidate feedback does not match its candidate')
    return record


def regeneration_intent(candidate, feedback):
    """Create editable intent text only; this function never calls a provider."""
    # Validate feedback.
    validate_feedback(feedback, candidate)
    strategy = candidate['candidate']['plan']['slot']['strategy']
    return (
        '基于我对上一版候选的具体试听反馈继续，但不要自动采用上一版。\n'
        '上一版策略：%s\n试听范围：%.3f–%.3f 秒\n结论：%s\n具体反馈：%s\n'
        '请从当前工作版本重新提出完整候选，保持现有范围、锁和依赖组；只针对反馈中指出的问题改进，'
        '不要臆测未提及的听感，也不要复用已经耗尽的调用授权。'
    ) % (strategy, feedback['interval']['start'], feedback['interval']['end'],
         feedback['verdict'], feedback['comment'])
