# An unreadable MachineGuid gives the hardware-only PC code

Status: kept (decided 2026-12-19, ticket 59 item 2; confirmed by the owner
2026-12-28)

## Context

The PC code is the hash of "MachineGuid|hardware UUID". The saved hardware UUID
is sealed with the MachineGuid, so when the registry read of the MachineGuid
fails the saved UUID cannot be used.

## Decision

When the MachineGuid cannot be read but PowerShell answers, the PC code is the
hash of the hardware UUID alone (`pc_identity._windows_identity`). It differs
from the code of the same PC with the MachineGuid readable. A Certificate
issued for the hardware-only code is accepted while the MachineGuid stays
unreadable, and refused on other hardware.

This is not a hole: the hardware UUID still ties the Certificate to the PC.

Tests in `tests/test_pc_code_stable.py`:
`test_an_unreadable_machine_guid_gives_the_hardware_only_code`,
`test_a_certificate_for_the_hardware_only_code_is_accepted_while_the_machine_guid_stays_unreadable` and
`test_a_certificate_for_the_hardware_only_code_is_refused_on_other_hardware`.

## Rejected

Refusing a PC whose MachineGuid cannot be read: it would lock out an honest PC
that was issued the hardware-only code. The owner's rule is: catch the cheater,
never lock out the honest PC.
