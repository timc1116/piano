# Historical commands executed from C:/Users/29227/Desktop/piano.
# DO NOT replay unchanged: choose NEW basetemp, XML, log and course paths.
# Existing logs/fixtures are evidence and must not be overwritten.
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'

# Exploration on pre-fix code: manually interrupted, no complete result.
# Reproduction below was then made safe by intercepting all unsafe writes.
.\.venv\Scripts\python.exe -m pytest tests/test_t1_review_fixes.py -q -p no:cacheprovider -k 'unsafe_document or exact_tick' --basetemp=work/T1-review-before --junitxml=docs/ai-arrangement-plan/evidence/T1-review-fixes-20261103/before-tests.xml *> docs/ai-arrangement-plan/evidence/T1-review-fixes-20261103/before-tests.txt

# Pre-fix source, safe instrumented regression tests: 39 failed, 2 passed, 9 deselected.
.\.venv\Scripts\python.exe -m pytest tests/test_t1_review_fixes.py -q -p no:cacheprovider -k 'unsafe_document or exact_tick' --basetemp=work/T1-review-before-safe --junitxml=docs/ai-arrangement-plan/evidence/T1-review-fixes-20261103/before-safe-tests.xml *> docs/ai-arrangement-plan/evidence/T1-review-fixes-20261103/before-safe-tests.txt

# First fixed tests: 53 passed (before additional import/range cases).
.\.venv\Scripts\python.exe -m pytest tests/test_t1_review_fixes.py tests/test_symbolic_m1_ui.py -q -p no:cacheprovider --basetemp=work/T1-review-focused-1 --junitxml=docs/ai-arrangement-plan/evidence/T1-review-fixes-20261103/focused-1.xml *> docs/ai-arrangement-plan/evidence/T1-review-fixes-20261103/focused-1.txt

# Final related regression: 214 passed.
.\.venv\Scripts\python.exe -m pytest tests/test_t1_review_fixes.py tests/test_symbolic_m1.py tests/test_symbolic_m1_ui.py tests/test_climax.py tests/test_climax_ui.py tests/test_time_grid.py tests/test_project_store.py -q -p no:cacheprovider --basetemp=work/T1-review-related --junitxml=docs/ai-arrangement-plan/evidence/T1-review-fixes-20261103/related-tests.xml *> docs/ai-arrangement-plan/evidence/T1-review-fixes-20261103/related-tests.txt

# Ten synthetic course cases: 10 passed.
.\.venv\Scripts\python.exe scripts/verify_symbolic_m1.py --out docs/ai-arrangement-plan/evidence/T1-review-fixes-20261103/mock-course > docs/ai-arrangement-plan/evidence/T1-review-fixes-20261103/mock-course.txt

# Full final regression: 1103 passed, 1 deselected (existing sandbox DPAPI test).
.\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider -k 'not test_dpapi_and_vault' --basetemp=work/T1-review-full --junitxml=docs/ai-arrangement-plan/evidence/T1-review-fixes-20261103/full-tests.xml *> docs/ai-arrangement-plan/evidence/T1-review-fixes-20261103/full-tests.txt

git diff --check

# Note: initial shell invocations printed log tails after pytest, so the shell
# success code does not preserve a separate pytest exit code. Results above
# are from pytest raw logs and JUnit, not inferred from outer-shell exit=0.
