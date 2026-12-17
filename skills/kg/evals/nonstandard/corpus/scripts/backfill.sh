#!/bin/sh
# Re-reads a day of gauge data after an outage.
day="$1"
python3 -m lib.gauge --day "$day"
