# A date over a year past the Certificate's end date is not believed

Status: in force until #174 ships (decided 2026-12-19, ticket 59; the owner
chose to replace it on 2026-12-28)

## Context

The app keeps the latest date it has seen on this PC (saved date, clock-change
log, file dates) so that a clock turned back is noticed offline. A clock set
years ahead by mistake, once, would leave a date far past the Certificate's end
date, and believing it would refuse a valid Certificate for good.

## Decision

A date more than a year (`MAX_PAST_END`, 366 days) past the end date is not
believed, wherever it comes from (`license._state_limit`,
`license.read_last_seen`, `clock_floor.known_floor`). A date less than a year
past the end date is believed and blocks a clock turned back.

The price: a PC nobody started for over a year after the end date can turn its
clock back once. The clock-change log closes most of that
(`test_a_clock_set_back_after_the_end_date_is_refused_by_the_event_log` in
`tests/test_clock_floor.py`).

Tests: `test_a_date_over_a_year_past_the_end_date_is_not_believed` and
`test_a_date_under_a_year_past_the_end_date_blocks_a_clock_turned_back` in
`tests/test_certificate_clock.py`.

## Rejected

Believing every saved date: one start with a wrong clock would lock an honest
PC out of a valid Certificate.

## Replaced

The owner's rule is: catch the cheater, never lock out the honest PC. The
366-day exception is a hole: setting the clock far ahead once switches the
check off. The new rule is #174; until it ships, the tests above pin the
behaviour described here.
