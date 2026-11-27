# Python comment coverage

Scope: the 137 tracked Python application modules in `piano_assistant/`. Tests, maintenance scripts, QML, translations, and dependencies are not counted.

| Measure | Previous team release | Updated team release |
| --- | ---: | ---: |
| Physical lines (including blanks) | 30,855 | 43,768 |
| Lines with descriptive Python comments | 432 | 13,345 |
| Comment coverage | 1.40% | **30.49%** |

Counting only standalone comments gives 13,317 / 43,768 = 30.43%. Measurement uses Python's tokenizer; hashes inside strings and docstrings do not count. Each line counts at most once.

Every Python module retains the same syntax tree and non-comment tokens as the previous team release. The English launcher and file association are unchanged.
