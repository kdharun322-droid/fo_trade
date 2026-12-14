"""The regression suite.

Run it with  ./fo test  from backend/, which is the only supported entry point:
it blanks every credential name before a single test module is imported, so no
test can reach the live Zerodha account. See agent/test.py for why that works.

Each test is named as a sentence about the behaviour it pins down, and the
runner prints those names, so a passing run reads as a description of what the
desk is supposed to do. Where a test exists because something was once wrong,
the docstring says what the wrong behaviour looked like -- the git log is the
other half of that story.
"""
