#!/usr/bin/env bash
# The RUNNER LOG PROOF line, formatted in ONE place.
#
# Why a file of its own: the line has to be printable by a fixture, so that what a test prints
# is the line that ships rather than a retyped copy of it. The version of this proof line that a
# test retyped would agree with the test and not with the run, which is the defect this whole
# audit exists to stop.
#
# proof_line reads the caller's variables - the same ones log-proof.sh sets - and prints the line.

proof_line() {
  echo "RUNNER LOG PROOF basis=$BASIS scope=$SCOPE control=${AUDIT_CONTROL:-none} run=$RUN_ID source=$SOURCE lines_local_raw=$lines_local_raw lines_stream_raw=$lines_stream_raw planted_removed_local=$planted_removed_local planted_removed_stream=$planted_removed_stream lines_local=$lines_local lines_stream=$lines_stream arithmetic=$arithmetic identical=$identical interleaved=$interleaved uncovered=$uncovered extra=$extra malformed=$malformed verdict=$verdict$EXTRA_FIELDS"
}
