#!/bin/csh -f
# Run from an active VNC session after adding Cadence to PATH.
if ( $#argv != 1 ) then
    echo 'Usage: csh start_virtuoso.csh /path/to/your/project'
    exit 2
endif
if ( ! $?DISPLAY ) then
    echo 'DISPLAY is not set. Run from the intended VNC session.'
    exit 2
endif
cd "$argv[1]"
if ( $status != 0 ) exit 1
exec virtuoso
