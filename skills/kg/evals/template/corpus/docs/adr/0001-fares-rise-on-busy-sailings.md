# 0001 - Fares rise on busy sailings

Status: Accepted

## Context
Late bookings on full boats crowd out commuters who book early.

## Decision
Once four fifths of the seats on a sailing are sold, every further seat costs a quarter more.

## Consequences
The booking form shows the higher fare before the passenger confirms.

See [fare calculation](../../src/ferryline/pricing.py#L8).
