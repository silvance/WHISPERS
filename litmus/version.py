"""The LITMUS version.

Builds before the program was renamed reported the version of the speech
library they were forked from, the same in every release. Each build is still
identified exactly by its build id and commit (see :mod:`litmus.buildinfo`).
"""

__version__ = "1.0.0"

# The name, and what its letters stand for. A litmus test is a quick
# indicator and not proof, which is what the tool gives: which material needs
# a linguist, which voice is worth a review. Shown in Help; see docs/name.md.
NAME = "LITMUS"
FULL_NAME = "Language Intelligence Triage: Multilingual Understanding & Screening"
# The line under the name: what the tool is for, in the order it is used.
TAGLINE = "Offline translation and audio triage"
