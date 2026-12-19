system_event_1.xml: Windows System log, Microsoft-Windows-Kernel-General event 1 ("system time changed"), in the layout
`wevtutil qe System /q:"*[System[Provider[@Name='Microsoft-Windows-Kernel-General'] and EventID=1]]" /f:xml /rd:true`
prints: one <Event> per entry, newest first, NewTime and OldTime in the EventData.
Eight entries, each the clock put back by about two seconds (Windows time sync), the pattern seen on the client PC
on 2026-12-19. THIS FILE IS A STAND-IN written in that layout (computer name TEST-PC); it is not the export itself.
Replace it with the real export from the client PC; tests/test_clock_floor.py reads only what is in it.
