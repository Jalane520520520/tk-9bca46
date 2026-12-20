Real rows from the client PC DESKTOP-449L4DB, read on 2026-12-19 with
    wevtutil qe System "/q:*[System[(EventID=1)]]" /f:xml /c:40 /rd:true
which prints one <Event> per entry, newest first, with no single root around them.

system_event_1.xml: the newest 20 of 27 Microsoft-Windows-Kernel-General event 1 entries ("system time changed"; NewTime
and OldTime in the EventData). Each is Windows' time sync moving the clock by a fraction of a second, or putting it back by
about two seconds; none is a jump of a day. (The other 7 entries are the same kind, 2026-11-23 to 2026-11-26.)
system_event_1_other_providers.xml: the 2 entries that also have event id 1 but come from other providers
(VMnetuserif, Microsoft-Windows-FilterManager). They are not clock changes and the reader must ignore them.
The PC has no System event 104 (log cleared).

tests/test_clock_floor.py reads these files as they are.
