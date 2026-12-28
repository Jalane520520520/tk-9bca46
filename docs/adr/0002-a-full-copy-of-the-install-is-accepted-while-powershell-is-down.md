# A full copy of the install is accepted while PowerShell is down

Status: in force until #175 ships (written down 2026-12-19 as "the owner
decides", never dated; the owner chose to replace it on 2026-12-28)

## Context

The PC code is the hash of the MachineGuid and the hardware UUID. PowerShell
reads the hardware UUID, and it is often slow, blocked or broken. So the UUID
read on a healthy start is saved, sealed with the MachineGuid
(`pc_identity.recall_hardware_uuid`), and used when PowerShell gives no answer
(`pc_identity._windows_identity`). A copy of the saved UUID on another PC does
not unseal, and a live UUID always wins over the saved one.

## Decision

A disk image or virtual-machine copy of the whole Windows install keeps the
MachineGuid and the saved UUID. On other hardware with PowerShell answering it
is refused; with PowerShell down it is accepted, like the original PC.

Test: `test_a_full_copy_of_the_install_is_accepted_while_powershell_is_down` in
`tests/test_pc_code_stable.py`.

## Rejected

Refusing every start PowerShell does not answer: the Certificate of an honest
PC would stop working whenever PowerShell is slow or blocked.

## Replaced

The owner's rule is: catch the cheater, never lock out the honest PC. Copying
the whole install and keeping PowerShell down is a trick, not an honest PC.
The fix is #175; until it ships, the test above pins the behaviour described
here.
