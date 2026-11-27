"""Plain-language project analysis presentation; no new musical inference."""


def analysis_summary(piece, analysis, review, language='en'):
    # Collect the selected entries as confirmed roles.
    confirmed_roles = [row for row in piece.get('annotations', {}).get('notes', [])
                       if row.get('role', {}).get('status') == 'user_confirmed']
    # Look up 'time_grid' on piece for grid.
    grid = piece.get('time_grid')
    # Look up 'candidates' on analysis.get('key', {}) for key candidates.
    key_candidates = analysis.get('key', {}).get('candidates', [])
    # Total the values for chord candidates.
    chord_candidates = sum(len(row.get('chord_candidates', []))
                           for row in analysis.get('segments', []))
    # Count items for motif candidates.
    motif_candidates = len(analysis.get('motif_candidates', []))
    # Look up 'review_flags' on analysis for flags.
    flags = analysis.get('review_flags', [])
    # Handle the case where language == 'en'.
    if language == 'en':
        lines = [
            'This is a program-generated evidence summary, not an aesthetic verdict or a claim that AI heard the recording.', '',
            '[Computed results]',
            '%d notes; %.2f seconds; saved version %s.' % (
                len(piece['notes']), piece['duration_seconds'], piece['version_id']),
            '%d rule-based review flags. No flags does not prove the transcription is accurate.' % len(flags), '',
            '[Candidate interpretations]',
            '%d key candidates; %d local chord candidates; %d outer-voice motif candidates.' % (
                len(key_candidates), chord_candidates, motif_candidates),
            'Candidates may compete. Counts are not confidence probabilities or quality scores.', '',
            '[Unknown and uncertain]',
            'Key: %s; meter: %s; tempo: %s.' % (
                analysis.get('key', {}).get('status', 'unknown'),
                piece.get('meter', {}).get('status', 'unknown'),
                piece.get('tempo', {}).get('status', 'unknown')),
            'Chord, voice, motif, and rest interpretations require human checking against the recording.', '',
            '[Human confirmation]',
            'Whole-piece review: %s; %d notes with user-confirmed roles; time grid: %s.' % (
                review.get('status', 'not_verified'), len(confirmed_roles),
                'confirmed' if grid and grid.get('status') == 'user_confirmed' else 'unconfirmed'),
        ]
        # Handle the case where flags.
        if flags:
            lines += ['', 'Priority listening checks:']
            # Accumulate lines for this step.
            lines += ['- %.2f–%.2f s: %s' % (row['start'], row['end'], row['message'])
                      for row in flags[:12]]
            # Handle the case where len(flags) > 12.
            if len(flags) > 12:
                # Collect this entry in lines.
                lines.append('- %d more; see the raw report.' % (len(flags) - 12))
        return '\n'.join(lines)
    lines = [
        '这是程序证据摘要，不是审美结论，也不表示 AI 已听过原录音。', '',
        '【计算结果】',
        '音符 %d 个；时长 %.2f 秒；当前显示保存版本 %s。' % (
            len(piece['notes']), piece['duration_seconds'], piece['version_id']),
        '规则提示 %d 处；未触发提示也不代表转录已经准确。' % len(flags), '',
        '【候选解释】',
        '调性候选 %d 个；局部和弦候选 %d 个；外声部动机候选 %d 个。' % (
            len(key_candidates), chord_candidates, motif_candidates),
        '候选可能互相竞争，数量不是置信概率或质量分数。', '',
        '【未知与不确定】',
        '调性状态：%s；拍号状态：%s；速度状态：%s。' % (
            analysis.get('key', {}).get('status', 'unknown'),
            piece.get('meter', {}).get('status', 'unknown'),
            piece.get('tempo', {}).get('status', 'unknown')),
        '和弦、声部、动机与休止都需要结合原录音人工核对。', '',
        '【人工确认】',
        '全曲核对：%s；用户确认声部音符 %d 个；时间网格：%s。' % (
            review.get('status', 'not_verified'), len(confirmed_roles),
            '已确认' if grid and grid.get('status') == 'user_confirmed' else '未确认'),
    ]
    # Handle the case where flags.
    if flags:
        lines += ['', '优先回听：']
        # Accumulate lines for this step.
        lines += ['- %.2f–%.2f 秒：%s' % (row['start'], row['end'], row['message'])
                  for row in flags[:12]]
        # Handle the case where len(flags) > 12.
        if len(flags) > 12:
            # Collect this entry in lines.
            lines.append('- 另有 %d 处，详见原始报告。' % (len(flags) - 12))
    return '\n'.join(lines)
