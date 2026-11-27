"""Candidate score meter, grouping and tap notation; quarters are the clock."""
from fractions import Fraction

DENOMINATORS = (2, 4, 8)
MAX_NUMERATOR = 12
ASYMMETRIC = {
    5: ((2, 3), (3, 2)),
    7: ((2, 2, 3), (2, 3, 2), (3, 2, 2)),
}


def grouping_choices(numerator, denominator):
    if type(numerator) is not int or not 1 <= numerator <= MAX_NUMERATOR or denominator not in DENOMINATORS:
        raise ValueError('Unsupported meter')
    # Exit early when denominator != 8.
    if denominator != 8:
        return ((1,) * numerator,)
    # Exit early when numerator in ASYMMETRIC.
    if numerator in ASYMMETRIC:
        return ASYMMETRIC[numerator]
    # Exit early when numerator % 3 == 0.
    if numerator % 3 == 0:
        return ((3,) * (numerator // 3),)
    # Exit early when numerator % 2 == 0.
    if numerator % 2 == 0:
        return ((2,) * (numerator // 2),)
    # Keep other odd eighth meters explicit rather than assuming a
    # particular asymmetric phrasing where no preference was supplied.
    return ((1,) * numerator,)


def definition(numerator, denominator, grouping=None):
    # Reject this input when type(denominator) is not int.
    if type(denominator) is not int:
        raise ValueError('Unsupported meter denominator')
    # Use grouping choices to compute choices.
    choices = grouping_choices(numerator, denominator)
    # Handle a missing grouping.
    if grouping is None:
        return choices[0]
    if (not isinstance(grouping, (list, tuple)) or any(type(k) is not int for k in grouping)
            or tuple(grouping) not in choices):
        raise ValueError('Invalid beat grouping')
    return tuple(grouping)


def denominator_for(numerator, settings, *, legacy_review=True):
    return settings.get('denominator', 8 if legacy_review and numerator == 6 else 4)


def tap_scale(denominator, grouping, unit):
    options = {2: {'half': 2.}, 4: {'quarter': 1.}, 8: {'eighth': .5}}
    # Handle the case where denominator == 8 and all((g == 3 for g in grouping)).
    if denominator == 8 and all(g == 3 for g in grouping):
        options[8]['dotted-quarter'] = 1.5
    # Handle the case where denominator == 8 and all((g == 2 for g in grouping)).
    if denominator == 8 and all(g == 2 for g in grouping):
        options[8]['quarter'] = 1.
    # Reject this input when unit not in options[denominator].
    if unit not in options[denominator]:
        raise ValueError('Invalid tap unit')
    return options[denominator][unit]


def default_tap(denominator, grouping):
    # Exit early when denominator == 2.
    if denominator == 2:
        return 'half'
    # Exit early when denominator == 4 or all((g == 2 for g in grouping)).
    if denominator == 4 or all(g == 2 for g in grouping):
        return 'quarter'
    return 'dotted-quarter' if all(g == 3 for g in grouping) else 'eighth'


def unit_quarters(denominator):
    return Fraction(4, denominator)
