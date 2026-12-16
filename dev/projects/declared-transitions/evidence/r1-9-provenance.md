# Package provenance record, 0.5.0

Template for the record that closes R1.9. The Lead's ruling of 14 December ([#174, 7714850594](https://github.com/banodoco/otto/issues/174#issuecomment-7714850594)) places it in the D1 handover, and it is written when the 0.50 tag is cut.

The record binds three identities to one another: the commit the package is built from, the tree that commit contains, and the wheel that is built from it. Each consumer proof is then repeated on the released wheel, as DT-7's first step.

| Field | Value |
| --- | --- |
| Source repository | `banodoco/otto` |
| Source commit | the 40-character SHA of the main commit the tag is cut from |
| Tree | the 40-character tree SHA of that commit, from `git rev-parse <commit>^{tree}` |
| Package tag | `v0.5.0`, at the source commit |
| Wheel file name | `banodoco_otto-0.5.0-py3-none-any.whl` |
| Wheel SHA-256 | the digest of the wheel built from that commit |
| Build command | the exact command that built the wheel |
| CI at the source commit | the run identifier of the repository suite that passed at that commit |
| Build host and time | the host name and the UTC time of the build |

## What the record must show

- **The tag is at the source commit.** `git rev-parse v0.5.0^{commit}` equals the source commit.
- **CI ran at that commit.** The suite run named above is at the source commit and passed. A run at any other commit does not close R1.9.
- **The wheel is built from that commit.** A clean build at the source commit, by the build command above, gives a wheel with the recorded digest. A second build at the same commit gives the same digest, or the difference is explained.
- **The consumers ran on this wheel.** Each consumer proof names the wheel digest it used, and that digest is the one recorded here.

## Filled in at the tag

This section is completed by whoever cuts the tag. Nothing below this line is a claim until then.

| Field | Value |
| --- | --- |
| Source commit | |
| Tree | |
| Wheel SHA-256 | |
| Build command | |
| CI at the source commit | |
| Build host and time | |

Signed, at the tag, by the owner.
